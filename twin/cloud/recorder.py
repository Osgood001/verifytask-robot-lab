"""Event-driven robot operation recorder (RGB-D frames + 6-DOF pose/joints + command log).

Records ONLY while a command (`move`, `io`, `execute_job`, `stop`) is actively executing,
and stops automatically when idle so disk usage stays minimal.
Data layout per day/session under `/Users/dp/Downloads/UR5-console/recordings/YYYY-MM-DD/<session_id>/`:
  - meta.json       : session metadata, camera intrinsics, holder info
  - events.jsonl    : every remote command + before/after 6-DOF pose & joints + result
  - telemetry.jsonl : ~5 Hz synchronized 6-DOF pose, 6-axis joints, velocities, I/O, linked frame file
  - frames/         : RGB JPEG + aligned Depth JPEG + sparse uint16 depth grid captured during motion
"""
import datetime
import json
import struct
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any

RECORDINGS_ROOT = Path("/Users/dp/Downloads/UR5-console/recordings")


def _now_iso() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="milliseconds")


class EpisodeRecorder:
    def __init__(self, console_url: str = "http://127.0.0.1:8765", root: Path = RECORDINGS_ROOT) -> None:
        self.console_url = console_url.rstrip("/")
        self.root = root
        self._lock = threading.Lock()
        self._session_dir: Path | None = None
        self._session_id: str | None = None
        self._frame_seq = 0
        self._event_seq = 0
        self._stop_evt = threading.Event()
        self._worker: threading.Thread | None = None

    def _ensure_session(self, holder: Any) -> Path:
        day = datetime.datetime.now().strftime("%Y-%m-%d")
        label = (holder or {}).get("label", "local") if isinstance(holder, dict) else "local"
        safe_label = "".join(c if c.isalnum() or c in "-_" else "_" for c in str(label))[:24] or "local"
        if self._session_dir is None or not self._session_dir.exists() or self._session_dir.parent.name != day:
            ts = datetime.datetime.now().strftime("%H%M%S")
            self._session_id = f"{ts}_{safe_label}"
            self._session_dir = self.root / day / self._session_id
            (self._session_dir / "frames").mkdir(parents=True, exist_ok=True)
            self._frame_seq = 0
            self._event_seq = 0
            meta = {
                "session_id": self._session_id,
                "started_at": _now_iso(),
                "holder": holder,
                "console_url": self.console_url,
            }
            (self._session_dir / "meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
        return self._session_dir

    def _capture_sample(self, sdir: Path, tag: str) -> dict[str, Any] | None:
        try:
            req = urllib.request.Request(f"{self.console_url}/state", headers={"X-RGBD-Preview": "1"})
            st = json.loads(urllib.request.urlopen(req, timeout=1.2).read().decode("utf-8"))
        except Exception:
            return None

        rgb_file = None
        depth_file = None
        grid_file = None
        cam_meta = None
        try:
            raw = urllib.request.urlopen(f"{self.console_url}/rgbd", timeout=1.2).read()
            if len(raw) >= 12:
                mlen, rlen, dlen = struct.unpack_from(">III", raw, 0)
                off = 12
                cam_meta = json.loads(raw[off:off + mlen].decode("utf-8"))
                off += mlen
                rgb = raw[off:off + rlen]
                off += rlen
                dep = raw[off:off + dlen]
                off += dlen
                grid = raw[off:]
                with self._lock:
                    self._frame_seq += 1
                    idx = self._frame_seq
                rgb_file = f"frames/rgb_{idx:05d}.jpg"
                depth_file = f"frames/depth_{idx:05d}.jpg"
                grid_file = f"frames/grid_{idx:05d}.bin"
                (sdir / rgb_file).write_bytes(rgb)
                (sdir / depth_file).write_bytes(dep)
                (sdir / grid_file).write_bytes(grid)
        except Exception:
            pass

        rec = {
            "ts": _now_iso(),
            "tag": tag,
            "pose_6d": st.get("pose"),
            "joint_deg": st.get("joint_deg"),
            "joint_vel_deg": st.get("joint_vel_deg"),
            "tcp_offset": st.get("tcp_offset"),
            "digital_in": st.get("digital_in"),
            "digital_out": st.get("digital_out"),
            "safety_mode": st.get("safety_mode"),
            "running": st.get("running"),
            "rgb": rgb_file,
            "depth": depth_file,
            "grid": grid_file,
            "camera_valid_pct": cam_meta.get("valid_pct") if isinstance(cam_meta, dict) else None,
        }
        with (sdir / "telemetry.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return rec

    def start_operation(self, holder: Any, action: str) -> Path:
        """Start capturing synchronized 6-DOF telemetry + RGB-D frames (~5 Hz) during an operation."""
        with self._lock:
            sdir = self._ensure_session(holder)
        self._capture_sample(sdir, f"{action}_before")
        self._stop_evt.clear()

        def _loop() -> None:
            while not self._stop_evt.is_set():
                t0 = time.monotonic()
                self._capture_sample(sdir, f"{action}_during")
                wait = max(0.05, 0.20 - (time.monotonic() - t0))
                self._stop_evt.wait(wait)

        self._worker = threading.Thread(target=_loop, daemon=True)
        self._worker.start()
        return sdir

    def finish_operation(
        self,
        sdir: Path,
        holder: Any,
        action: str,
        payload: dict[str, Any],
        status: int,
        result: dict[str, Any],
    ) -> dict[str, Any]:
        """Stop active frame capture, take one post-action frame, and log the full command event."""
        self._stop_evt.set()
        if self._worker is not None:
            self._worker.join(timeout=1.5)
            self._worker = None
        after = self._capture_sample(sdir, f"{action}_after")
        with self._lock:
            self._event_seq += 1
            ev_id = self._event_seq
            frame_count = self._frame_seq
        event = {
            "event_id": ev_id,
            "ts": _now_iso(),
            "holder": holder,
            "action": action,
            "payload": payload,
            "http_status": status,
            "result": result,
            "post_pose_6d": after.get("pose_6d") if after else None,
            "post_joint_deg": after.get("joint_deg") if after else None,
            "post_rgb": after.get("rgb") if after else None,
        }
        with (sdir / "events.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")
        return {
            "session": self._session_id,
            "path": str(sdir),
            "events": ev_id,
            "frames": frame_count,
        }

    def info(self) -> dict[str, Any]:
        return {
            "enabled": True,
            "mode": "event_driven (records only during active commands)",
            "root": str(self.root),
            "current_session": self._session_id,
            "current_path": str(self._session_dir) if self._session_dir else None,
            "frames_captured": self._frame_seq,
            "events_logged": self._event_seq,
        }
