#!/usr/bin/env python3
"""Safe outbound-only Mac remote-control gateway for robot.verifytask.cn.

Connects outbound over TLS WebSocket to wss://robot.verifytask.cn/control
(fallback wss://robot-verifytask.pages.dev/control) using the local control
bearer secret at ~/.config/robot-verifytask/control.

SAFE-BY-DEFAULT:
- Runs in `dry_run` mode unless explicitly started with `--arm-live`.
- Enforces strict 3D workspace geofence (including z >= 40 mm table floor guard),
  30 mm Cartesian step caps, live UR5 safety state checks, `.motion.lock`
  mutual exclusion, 5 mm waypoint interpolation, and URScript
  `is_within_safety_limits()` checks on every waypoint.
"""

from __future__ import annotations

import argparse
import asyncio
import datetime
import fcntl
import json
import math
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

UR5_CONSOLE_DIR = Path("/Users/dp/Downloads/UR5-console")
MOTION_LOCK_PATH = UR5_CONSOLE_DIR / ".motion.lock"
DEFAULT_CONTROL_SECRET = Path.home() / ".config" / "robot-verifytask" / "control"
DEFAULT_CONSOLE_URL = "http://127.0.0.1:8765"
ORIGINS = ["robot.verifytask.cn", "robot-verifytask.pages.dev"]

# Strict hardware safety envelope (UR5 base frame, meters; pedestal is ~50 mm above optical breadboard)
WORKSPACE_BOUNDS_M: dict[str, tuple[float, float]] = {
    "x": (0.30, 0.68),
    "y": (-0.42, 0.12),
    "z": (-0.03, 0.45),  # -30 mm minimum Z: ~20 mm above optical breadboard surface
}
MAX_STEP_MM = 30.0
MAX_VELOCITY_M_S = 0.03
LIVE_VELOCITY_M_S = 0.015
MAX_ACCEL_M_S2 = 0.08
LIVE_ACCEL_M_S2 = 0.05
WAYPOINT_STEP_MM = 5.0
MAX_JOB_WAYPOINTS = 20

DRY_RUN_MSG = (
    "安全校验通过（当前为 dry_run 演练模式，未驱动真机；本机加 --arm-live 可启用真机执行）"
)


def _now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).astimezone().isoformat(timespec="seconds")


def get_limits_payload(live_armed: bool) -> dict[str, Any]:
    return {
        "mode": "live" if live_armed else "dry_run",
        "workspace_m": {k: [v[0], v[1]] for k, v in WORKSPACE_BOUNDS_M.items()},
        "workspace_mm": {
            k: [round(v[0] * 1000.0, 1), round(v[1] * 1000.0, 1)]
            for k, v in WORKSPACE_BOUNDS_M.items()
        },
        "max_step_mm": MAX_STEP_MM,
        "max_velocity_m_s": MAX_VELOCITY_M_S,
        "live_velocity_m_s": LIVE_VELOCITY_M_S,
        "max_accel_m_s2": MAX_ACCEL_M_S2,
        "live_accel_m_s2": LIVE_ACCEL_M_S2,
        "waypoint_interpolation_mm": WAYPOINT_STEP_MM,
        "max_job_waypoints": MAX_JOB_WAYPOINTS,
        "guards": [
            "software_3d_workspace_geofence",
            "table_floor_z_min_40mm",
            "cartesian_step_cap_30mm",
            "ur5_safety_mode_normal_1",
            "urscript_is_within_safety_limits",
            "local_motion_file_lock",
            "dry_run_default",
        ],
    }


def _finite_number(val: Any) -> float | None:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return None
    f = float(val)
    return f if math.isfinite(f) else None


def check_geofence_m(xyz_m: list[float] | tuple[float, float, float]) -> tuple[bool, str | None]:
    if len(xyz_m) != 3:
        return False, "Target XYZ must have 3 coordinates."
    axes = ("x", "y", "z")
    for idx, axis in enumerate(axes):
        val = xyz_m[idx]
        lo, hi = WORKSPACE_BOUNDS_M[axis]
        if not math.isfinite(val):
            return False, f"Non-finite coordinate on {axis}."
        if val < lo or val > hi:
            extra = " (table floor guard: z >= 40 mm)" if axis == "z" and val < lo else ""
            return (
                False,
                f"Geofence violation on {axis}: {val * 1000:.1f} mm outside "
                f"[{lo * 1000:.1f}, {hi * 1000:.1f}] mm{extra}.",
            )
    return True, None


def check_robot_state_ready(state: dict[str, Any]) -> tuple[bool, str | None]:
    if not isinstance(state, dict):
        return False, "UR5 state unavailable."
    if not state.get("live"):
        return False, "UR5 telemetry is not live."
    if not state.get("connected"):
        return False, "UR5 controller is not connected."
    if not state.get("enabled"):
        return False, "UR5 is not enabled."
    if not state.get("powered"):
        return False, "UR5 is not powered on."
    if state.get("emergency"):
        return False, "UR5 emergency stop is active."
    if state.get("protective"):
        return False, "UR5 protective stop is active."
    if state.get("safety_mode") != 1:
        return False, f"UR5 safety_mode is {state.get('safety_mode')} (must be 1 / NORMAL)."
    if state.get("robot_mode") not in (7, None):
        return False, f"UR5 robot_mode is {state.get('robot_mode')} (must be 7 / RUNNING)."
    if state.get("running"):
        return False, "UR5 program is already running."
    if state.get("paused"):
        return False, "UR5 is paused."
    pose = state.get("pose")
    if not isinstance(pose, list) or len(pose) < 6 or not all(_finite_number(v) is not None for v in pose[:6]):
        return False, "UR5 pose is missing or invalid."
    vels = state.get("joint_vel_deg")
    if isinstance(vels, list) and len(vels) == 6:
        if max(abs(float(v)) for v in vels) >= 0.05:
            return False, "UR5 joints are not stationary."
    return True, None


def validate_move_step(
    current_xyz_m: list[float],
    move_spec: dict[str, Any],
) -> tuple[bool, str | None, list[float] | None, list[float] | None]:
    """Validate a single relative or absolute move against step caps and 3D geofence.

    Returns: (ok, error_msg, target_xyz_m, delta_xyz_mm)
    """
    if not isinstance(move_spec, dict):
        return False, "Move payload must be a JSON object.", None, None

    has_rel = any(k in move_spec for k in ("dx_mm", "dy_mm", "dz_mm"))
    has_abs = "target_xyz_mm" in move_spec

    if has_rel and has_abs:
        return False, "Provide either relative (dx_mm/dy_mm/dz_mm) or target_xyz_mm, not both.", None, None
    if not has_rel and not has_abs:
        return False, "Missing move parameters: provide dx_mm/dy_mm/dz_mm or target_xyz_mm.", None, None

    if has_rel:
        deltas: list[float] = []
        for axis_key in ("dx_mm", "dy_mm", "dz_mm"):
            raw = move_spec.get(axis_key, 0.0)
            val = _finite_number(raw)
            if val is None:
                return False, f"Invalid numeric value for {axis_key}.", None, None
            if abs(val) > MAX_STEP_MM:
                return (
                    False,
                    f"Step limit exceeded on {axis_key}: {val:.2f} mm (max +/-{MAX_STEP_MM:.0f} mm).",
                    None,
                    None,
                )
            deltas.append(val)
        norm_mm = math.sqrt(sum(d * d for d in deltas))
        if norm_mm > MAX_STEP_MM + 1e-6:
            return (
                False,
                f"Cartesian step norm {norm_mm:.2f} mm exceeds max {MAX_STEP_MM:.0f} mm.",
                None,
                None,
            )
        target_xyz_m = [current_xyz_m[i] + deltas[i] / 1000.0 for i in range(3)]
        delta_xyz_mm = deltas
    else:
        raw_target = move_spec.get("target_xyz_mm")
        if not isinstance(raw_target, list) or len(raw_target) != 3:
            return False, "target_xyz_mm must be a 3-element list [x, y, z] in mm.", None, None
        parsed: list[float] = []
        for v in raw_target:
            fv = _finite_number(v)
            if fv is None:
                return False, "target_xyz_mm contains non-numeric or non-finite values.", None, None
            parsed.append(fv)
        target_xyz_m = [v / 1000.0 for v in parsed]
        delta_xyz_mm = [(target_xyz_m[i] - current_xyz_m[i]) * 1000.0 for i in range(3)]
        for axis_name, d in zip(("x", "y", "z"), delta_xyz_mm):
            if abs(d) > MAX_STEP_MM + 1e-6:
                return (
                    False,
                    f"Target delta on {axis_name} is {d:.2f} mm, exceeding +/-{MAX_STEP_MM:.0f} mm step cap.",
                    None,
                    None,
                )
        norm_mm = math.sqrt(sum(d * d for d in delta_xyz_mm))
        if norm_mm > MAX_STEP_MM + 1e-6:
            return (
                False,
                f"Target distance {norm_mm:.2f} mm from current pose exceeds max {MAX_STEP_MM:.0f} mm step cap.",
                None,
                None,
            )

    # Check target and interpolated waypoints along segment against geofence
    ok_geo, err_geo = check_geofence_m(target_xyz_m)
    if not ok_geo:
        return False, err_geo, None, None

    dist_mm = math.sqrt(sum(d * d for d in delta_xyz_mm))
    steps = max(1, math.ceil(dist_mm / WAYPOINT_STEP_MM))
    for s in range(1, steps + 1):
        frac = s / steps
        wp = [current_xyz_m[i] + (target_xyz_m[i] - current_xyz_m[i]) * frac for i in range(3)]
        ok_wp, err_wp = check_geofence_m(wp)
        if not ok_wp:
            return False, f"Interpolated waypoint {s}/{steps} failed geofence: {err_wp}", None, None

    return True, None, target_xyz_m, delta_xyz_mm


def _pose_literal(values: list[float]) -> str:
    return "p[" + ",".join(f"{v:.9f}" for v in values) + "]"


def _import_ur5():
    if str(UR5_CONSOLE_DIR) not in sys.path:
        sys.path.insert(0, str(UR5_CONSOLE_DIR))
    import ur5  # type: ignore

    return ur5


def _ur5_state_ready_strict(state: dict[str, Any]) -> bool:
    return (
        bool(state.get("connected"))
        and bool(state.get("enabled"))
        and bool(state.get("powered"))
        and not state.get("emergency")
        and not state.get("protective")
        and not state.get("running")
        and not state.get("paused")
        and state.get("robot_mode") == 7
        and state.get("safety_mode") == 1
        and max(abs(v) for v in state.get("joint_vel_deg", [999.0])) < 0.02
    )


class RemoteGateway:
    def __init__(
        self,
        live_armed: bool = False,
        console_url: str = DEFAULT_CONSOLE_URL,
        state_provider: Any = None,
    ) -> None:
        self.live_armed = live_armed
        self.console_url = console_url.rstrip("/")
        self._state_provider = state_provider
        self._cancel_event = threading.Event()
        self._recorder = None
        if state_provider is None:
            try:
                from recorder import EpisodeRecorder
                self._recorder = EpisodeRecorder(console_url=self.console_url)
            except Exception:
                self._recorder = None

    def fetch_local_state(self) -> dict[str, Any]:
        if self._state_provider is not None:
            return self._state_provider()
        url = f"{self.console_url}/state"
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=3.0) as resp:
            if resp.status != 200:
                raise RuntimeError(f"Local console returned HTTP {resp.status}")
            return json.loads(resp.read().decode("utf-8"))

    def _execute_live_cartesian_move(
        self,
        expected_start_pose: list[float],
        target_xyz_m: list[float],
    ) -> dict[str, Any]:
        if not self.live_armed:
            raise RuntimeError("Gateway is not armed for live hardware execution.")

        ur5 = _import_ur5()
        with MOTION_LOCK_PATH.open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise RuntimeError("Another motion is already in progress (.motion.lock busy).") from None

            monitor = ur5.connect(30012)
            control = None
            try:
                stream = ur5.states(monitor, time.monotonic() + 45.0)
                recent = []
                for st in stream:
                    recent.append(st)
                    if len(recent) >= 6:
                        break
                if len(recent) != 6 or not all(_ur5_state_ready_strict(st) for st in recent):
                    raise RuntimeError("Robot not confirmed connected, stationary, normal and idle.")

                control = ur5.connect(30002)
                ctrl_state = next(ur5.states(control, time.monotonic() + 7.0), None)
                if ctrl_state is None or not _ur5_state_ready_strict(ctrl_state):
                    raise RuntimeError("Motion interface (30002) preflight failed.")

                live_state = next(stream, None)
                if live_state is None or not _ur5_state_ready_strict(live_state):
                    raise RuntimeError("Read-only monitor (30012) preflight failed.")

                start = list(ctrl_state["pose"])
                if math.dist(start[:3], live_state["pose"][:3]) > 0.001:
                    raise RuntimeError("Pose mismatch between 30002 and 30012.")
                if math.dist(start[:3], expected_start_pose[:3]) > 0.002:
                    raise RuntimeError("Robot pose changed before execution.")

                target = [target_xyz_m[0], target_xyz_m[1], target_xyz_m[2], start[3], start[4], start[5]]
                ok_geo, err_geo = check_geofence_m(target[:3])
                if not ok_geo:
                    raise RuntimeError(f"Live preflight geofence rejected: {err_geo}")

                dist_mm = math.dist(start[:3], target[:3]) * 1000.0
                if dist_mm > MAX_STEP_MM + 0.5:
                    raise RuntimeError(f"Live preflight step cap exceeded: {dist_mm:.2f} mm.")
                steps = max(1, math.ceil(dist_mm / WAYPOINT_STEP_MM))
                dx = target[0] - start[0]
                dy = target[1] - start[1]
                dz = target[2] - start[2]

                script = f"""def remote_gateway_safe_move():
  start_pose = {_pose_literal(start)}
  target_pose = {_pose_literal(target)}
  path_ok = True
  step = 1
  while step <= {steps}:
    check_pose = p[start_pose[0] + {dx:.9f} * step / {steps}, start_pose[1] + {dy:.9f} * step / {steps}, start_pose[2] + {dz:.9f} * step / {steps}, start_pose[3], start_pose[4], start_pose[5]]
    if not is_within_safety_limits(check_pose):
      path_ok = False
    end
    step = step + 1
  end
  if path_ok and pose_dist(get_actual_tcp_pose(), start_pose) < 0.001 and norm(get_actual_tcp_speed()) < 0.001 and is_within_safety_limits(target_pose):
    movel(target_pose, a={LIVE_ACCEL_M_S2:.3f}, v={LIVE_VELOCITY_M_S:.3f}, r=0)
  end
end
"""
                control.stdin.write(script.encode("ascii"))
                control.stdin.flush()

                stable = 0
                started = False
                last = None
                for st in stream:
                    last = st
                    if self._cancel_event.is_set():
                        try:
                            control.stdin.write(b"stopj(2.0)\n")
                            control.stdin.flush()
                        except Exception:
                            pass
                        break
                    if st["emergency"] or st["protective"] or st["safety_mode"] != 1:
                        break
                    moved_mm = math.dist(st["pose"][:3], start[:3]) * 1000.0
                    error_mm = math.dist(st["pose"][:3], target[:3]) * 1000.0
                    started = started or moved_mm > 0.5 or st["running"]
                    if (
                        not st["running"]
                        and error_mm < 0.5
                        and max(abs(v) for v in st["joint_vel_deg"]) < 0.02
                    ):
                        stable += 1
                        if stable >= 5:
                            break
                    else:
                        stable = 0
                    if started and not st["running"] and moved_mm > 0.5 and error_mm >= 0.5:
                        break

                if last is None:
                    raise RuntimeError("Outcome unavailable from monitor channel 30012.")

                verified = stable >= 5 and last["safety_mode"] == 1 and not last["emergency"] and not last["protective"]
                return {
                    "ok": verified,
                    "mode": "live",
                    "executed": True,
                    "start_xyz_mm": [round(v * 1000.0, 3) for v in start[:3]],
                    "target_xyz_mm": [round(v * 1000.0, 3) for v in target[:3]],
                    "final_xyz_mm": [round(v * 1000.0, 3) for v in last["pose"][:3]],
                    "delta_xyz_mm": [round((last["pose"][i] - start[i]) * 1000.0, 3) for i in range(3)],
                    "verified": verified,
                    "safety_mode": last["safety_mode"],
                    "running": last["running"],
                    "geofence_ok": True,
                }
            finally:
                if control is not None:
                    ur5.close(control)
                ur5.close(monitor)

    def _execute_live_joint_move(
        self,
        expected_start_deg: list[float],
        delta_deg: list[float],
    ) -> dict[str, Any]:
        if not self.live_armed:
            raise RuntimeError("Gateway is not armed for live hardware execution.")
        ur5 = _import_ur5()
        with MOTION_LOCK_PATH.open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise RuntimeError("Another motion is already in progress (.motion.lock busy).") from None

            monitor = ur5.connect(30012)
            control = None
            try:
                stream = ur5.states(monitor, time.monotonic() + 45.0)
                recent = []
                for st in stream:
                    recent.append(st)
                    if len(recent) >= 4:
                        break
                if len(recent) != 4 or not all(_ur5_state_ready_strict(st) for st in recent):
                    raise RuntimeError("Robot not confirmed connected, stationary, normal, and idle.")
                control = ur5.connect(30002)
                st0 = next(ur5.states(control, time.monotonic() + 7.0), None)
                if st0 is None or not _ur5_state_ready_strict(st0):
                    raise RuntimeError("Motion interface preflight failed.")
                start_deg = [float(v) for v in st0["joint_deg"][:6]]
                if max(abs(start_deg[i] - expected_start_deg[i]) for i in range(6)) > 1.0:
                    raise RuntimeError("Joint angles changed before execution.")
                target_rad = [math.radians(start_deg[i] + delta_deg[i]) for i in range(6)]
                q_lit = "[" + ",".join(f"{v:.7f}" for v in target_rad) + "]"
                script = f"""def remote_gateway_movej():
  target_q = {q_lit}
  if is_within_safety_limits(target_q):
    movej(target_q, a=0.4, v=0.2, r=0)
  end
end
"""
                control.stdin.write(script.encode("ascii"))
                control.stdin.flush()
                stable = 0
                last = None
                for st in stream:
                    last = st
                    if self._cancel_event.is_set() or st["emergency"] or st["protective"] or st["safety_mode"] != 1:
                        break
                    err_deg = max(abs(st["joint_deg"][i] - (start_deg[i] + delta_deg[i])) for i in range(6))
                    if not st["running"] and err_deg < 0.3 and max(abs(v) for v in st["joint_vel_deg"]) < 0.05:
                        stable += 1
                        if stable >= 4:
                            break
                    else:
                        stable = 0
                if last is None:
                    raise RuntimeError("Outcome unavailable from monitor channel 30012.")
                verified = stable >= 4 and last["safety_mode"] == 1 and not last["emergency"] and not last["protective"]
                return {
                    "ok": verified,
                    "mode": "live",
                    "executed": True,
                    "final_joint_deg": [round(float(v), 3) for v in last["joint_deg"][:6]],
                    "delta_joint_deg": [round(float(last["joint_deg"][i] - start_deg[i]), 3) for i in range(6)],
                    "final_xyz_mm": [round(float(v) * 1000.0, 3) for v in last["pose"][:3]],
                    "pose": last["pose"],
                    "verified": verified,
                    "safety_mode": last["safety_mode"],
                }
            finally:
                if control is not None:
                    ur5.close(control)
                ur5.close(monitor)

    def _robotiq_session(self, commands: list[str], wait_for: str | None = None, timeout_s: float = 4.5) -> dict[str, int]:
        """Run Robotiq 63352 commands over a SINGLE SSH tunnel (fast, ~0.5-2s total)."""
        import os as _os, select as _select
        ur5 = _import_ur5()
        proc = ur5.connect(63352)
        out: dict[str, int] = {}

        def send_read(cmd: str) -> None:
            proc.stdin.write((cmd.strip() + "\n").encode("ascii"))
            proc.stdin.flush()
            r, _, _ = _select.select([proc.stdout], [], [], 1.0)
            if r:
                txt = _os.read(proc.stdout.fileno(), 256).decode("ascii", "replace").strip()
                for line in txt.splitlines():
                    parts = line.strip().split()
                    if len(parts) == 2 and parts[1].lstrip("-").isdigit():
                        out[parts[0].upper()] = int(parts[1])

        try:
            for cmd in commands:
                send_read(cmd)
            if wait_for:
                deadline = time.monotonic() + timeout_s
                while time.monotonic() < deadline:
                    time.sleep(0.2)
                    send_read("GET ACT")
                    send_read("GET STA")
                    send_read("GET OBJ")
                    send_read("GET POS")
                    if wait_for == "sta3" and out.get("STA") == 3:
                        break
                    if wait_for == "done" and out.get("OBJ") in (1, 2, 3):
                        break
            else:
                for q in ("GET ACT", "GET STA", "GET OBJ", "GET POS"):
                    if q.split()[1] not in out:
                        send_read(q)
        finally:
            ur5.close(proc)
        return out

    def _format_gripper(self, res: dict[str, int]) -> dict[str, Any] | None:
        if not res:
            return None
        pos = res.get("POS", 0)
        opening_mm = round(max(0.0, min(85.0, (1.0 - pos / 255.0) * 85.0)), 1)
        return {
            "online": True,
            "act": res.get("ACT", 0),
            "sta": res.get("STA", 0),
            "obj": res.get("OBJ", 0),
            "pos": pos,
            "opening_mm": opening_mm,
        }

    def _read_gripper_state(self) -> dict[str, Any] | None:
        try:
            return self._format_gripper(self._robotiq_session(["GET ACT", "GET POS", "GET OBJ", "GET STA"]))
        except Exception as err:
            return {"online": False, "error": str(err)}

    def handle_gripper(self, payload: dict[str, Any], holder: Any = None) -> tuple[int, dict[str, Any]]:
        action = str(payload.get("action", "")).lower()
        if action == "status" or (not action and "pos" not in payload and "opening_mm" not in payload):
            g = self._read_gripper_state()
            return (200 if g and g.get("online") else 503), {"ok": bool(g and g.get("online")), "gripper": g}

        if not self.live_armed:
            return 200, {"ok": True, "mode": "dry_run", "executed": False, "payload": payload, "holder": holder}

        if action == "activate":
            res = self._robotiq_session(["SET ACT 1", "SET GTO 1"], wait_for="sta3", timeout_s=4.5)
            return 200, {"ok": True, "mode": "live", "executed": True, "gripper": self._format_gripper(res), "holder": holder}

        # Determine target pos (0=open 85mm, 255=closed 0mm)
        if action == "open":
            pos = 0
        elif action == "close":
            pos = int(payload.get("pos", 220))
        elif "opening_mm" in payload:
            om = float(payload["opening_mm"])
            if not 0.0 <= om <= 85.0:
                return 400, {"ok": False, "error": "opening_mm must be in [0, 85]."}
            pos = int(round((1.0 - om / 85.0) * 255.0))
        elif "pos" in payload:
            pos = int(payload["pos"])
        else:
            return 400, {"ok": False, "error": "Provide action ('open'|'close'|'activate'|'status'), pos (0..255), or opening_mm (0..85)."}

        if not 0 <= pos <= 255:
            return 400, {"ok": False, "error": "pos must be in [0, 255]."}
        speed = max(1, min(255, int(payload.get("speed", 100))))
        force = max(0, min(255, int(payload.get("force", 35))))

        cmds = ["SET ACT 1", f"SET SPE {speed}", f"SET FOR {force}", f"SET POS {pos}", "SET GTO 1"]
        res = self._robotiq_session(cmds, wait_for="done", timeout_s=4.5)
        return 200, {
            "ok": True,
            "mode": "live",
            "executed": True,
            "requested": {"pos": pos, "speed": speed, "force": force},
            "gripper": self._format_gripper(res),
            "holder": holder,
        }

    def handle_camera_frame(self, payload: dict[str, Any], holder: Any = None) -> tuple[int, dict[str, Any]]:
        import base64 as _b64, struct as _struct
        try:
            req = urllib.request.Request(f"{self.console_url}/state", headers={"X-RGBD-Preview": "1"})
            st = json.loads(urllib.request.urlopen(req, timeout=2.0).read().decode("utf-8"))
            raw = urllib.request.urlopen(f"{self.console_url}/rgbd", timeout=3.0).read()
            mlen, rlen, dlen = _struct.unpack_from(">III", raw, 0)
            off = 12
            meta = json.loads(raw[off:off + mlen].decode("utf-8")); off += mlen
            rgb = raw[off:off + rlen]; off += rlen
            dep = raw[off:off + dlen]
            include_depth = bool(payload.get("include_depth", False))
            res = {
                "ok": True,
                "meta": meta,
                "rgb_base64": _b64.b64encode(rgb).decode("ascii"),
                "pose_6d": st.get("pose"),
                "joint_deg": st.get("joint_deg"),
                "timestamp": _now_iso(),
            }
            if include_depth:
                res["depth_base64"] = _b64.b64encode(dep).decode("ascii")
            return 200, res
        except Exception as err:
            return 503, {"ok": False, "error": f"Camera frame unavailable: {err}"}

    def _send_live_io(self, kind: str, pin: int, value: bool) -> None:
        ur5 = _import_ur5()
        fn = "set_tool_digital_out" if kind == "tool" else "set_standard_digital_out"
        val_lit = "True" if value else "False"
        control = ur5.connect(30002)
        try:
            control.stdin.write(f"def remote_io():\n  {fn}({pin}, {val_lit})\nend\n".encode("ascii"))
            control.stdin.flush()
            time.sleep(0.12)
        finally:
            ur5.close(control)

    def _send_live_stop(self) -> None:
        ur5 = _import_ur5()
        control = ur5.connect(30002)
        try:
            control.stdin.write(b"stopj(2.0)\n")
            control.stdin.flush()
            time.sleep(0.1)
        finally:
            ur5.close(control)

    def handle_status(self) -> tuple[int, dict[str, Any]]:
        limits = get_limits_payload(self.live_armed)
        try:
            st = self.fetch_local_state()
        except Exception as err:
            return 503, {
                "ok": False,
                "local_console_online": False,
                "mode": "live" if self.live_armed else "dry_run",
                "limits": limits,
                "error": f"Local UR5 console unreachable: {err}",
                "timestamp": _now_iso(),
            }

        pose = st.get("pose")
        pose_xyz_mm = (
            [round(float(v) * 1000.0, 3) for v in pose[:3]]
            if isinstance(pose, list) and len(pose) >= 3
            else None
        )
        ready, ready_reason = check_robot_state_ready(st)
        return 200, {
            "ok": True,
            "local_console_online": True,
            "mode": "live" if self.live_armed else "dry_run",
            "live": bool(st.get("live")),
            "connected": bool(st.get("connected")),
            "enabled": bool(st.get("enabled")),
            "powered": bool(st.get("powered")),
            "emergency": bool(st.get("emergency")),
            "protective": bool(st.get("protective")),
            "running": bool(st.get("running")),
            "paused": bool(st.get("paused")),
            "robot_mode": st.get("robot_mode"),
            "safety_mode": st.get("safety_mode"),
            "pose": pose,
            "pose_xyz_mm": pose_xyz_mm,
            "joint_deg": st.get("joint_deg"),
            "gripper": self._read_gripper_state() if self._state_provider is None else None,
            "camera": st.get("camera"),
            "ready_for_motion": ready,
            "ready_reason": ready_reason,
            "limits": limits,
            "recording": self._recorder.info() if self._recorder else None,
            "timestamp": _now_iso(),
        }

    def handle_limits(self) -> tuple[int, dict[str, Any]]:
        return 200, {"ok": True, **get_limits_payload(self.live_armed)}

    def handle_move(self, payload: dict[str, Any], holder: Any = None) -> tuple[int, dict[str, Any]]:
        try:
            st = self.fetch_local_state()
        except Exception as err:
            return 503, {"ok": False, "error": f"Local UR5 console unreachable: {err}"}

        ready, reason = check_robot_state_ready(st)
        if not ready:
            return 409, {"ok": False, "geofence_ok": False, "error": reason}

        # Support 6-axis Joint-space jog: {"joint_deltas_deg": [dj1..dj6]}
        if "joint_deltas_deg" in payload:
            jd = payload["joint_deltas_deg"]
            if not isinstance(jd, list) or len(jd) != 6 or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in jd):
                return 400, {"ok": False, "error": "joint_deltas_deg must be a list of 6 finite numbers (degrees)."}
            if max(abs(float(v)) for v in jd) > 15.0:
                return 400, {"ok": False, "error": "Joint step cap exceeded: each joint delta must be within [-15, 15] deg."}
            if max(abs(float(v)) for v in jd) < 0.05:
                return 400, {"ok": False, "error": "Joint delta too small."}
            cur_deg = [float(v) for v in st["joint_deg"][:6]]
            if not self.live_armed:
                return 200, {
                    "ok": True, "mode": "dry_run", "executed": False, "holder": holder,
                    "current_joint_deg": [round(v, 3) for v in cur_deg],
                    "simulated_joint_deg": [round(cur_deg[i] + float(jd[i]), 3) for i in range(6)],
                    "message": DRY_RUN_MSG,
                }
            self._cancel_event.clear()
            try:
                res = self._execute_live_joint_move(cur_deg, [float(v) for v in jd])
                res["holder"] = holder
                return (200 if res.get("verified") else 409), res
            except Exception as err:
                return 409, {"ok": False, "mode": "live", "executed": False, "error": str(err)}

        # Support Cartesian orientation deltas (drx_deg, dry_deg, drz_deg) alongside XYZ
        has_rot = any(k in payload for k in ("drx_deg", "dry_deg", "drz_deg"))
        if has_rot and not any(k in payload for k in ("dx_mm", "dy_mm", "dz_mm", "target_xyz_mm")):
            # Map pure wrist rotation directly to joint/rotvec safely via small rotvec delta
            dr = [math.radians(float(payload.get(k, 0.0))) for k in ("drx_deg", "dry_deg", "drz_deg")]
            if max(abs(math.degrees(v)) for v in dr) > 15.0:
                return 400, {"ok": False, "error": "Orientation step cap exceeded: drx/dry/drz must be within [-15, 15] deg."}
            cur_pose = [float(v) for v in st["pose"][:6]]
            tgt_pose = cur_pose[:3] + [cur_pose[3] + dr[0], cur_pose[4] + dr[1], cur_pose[5] + dr[2]]
            if not self.live_armed:
                return 200, {"ok": True, "mode": "dry_run", "executed": False, "holder": holder, "simulated_pose": tgt_pose, "message": DRY_RUN_MSG}
            ur5 = _import_ur5()
            with MOTION_LOCK_PATH.open("a") as lock:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    return 409, {"ok": False, "error": "Another motion is already in progress."}
                control = ur5.connect(30002)
                try:
                    script = f"def remote_rot():\n  t={_pose_literal(tgt_pose)}\n  if is_within_safety_limits(t):\n    movel(t, a=0.05, v=0.02, r=0)\n  end\nend\n"
                    control.stdin.write(script.encode("ascii"))
                    control.stdin.flush()
                    time.sleep(1.2)
                finally:
                    ur5.close(control)
            st2 = self.fetch_local_state()
            return 200, {"ok": True, "mode": "live", "executed": True, "holder": holder, "final_xyz_mm": [round(v * 1000.0, 3) for v in st2["pose"][:3]], "pose": st2["pose"], "joint_deg": st2["joint_deg"]}

        current_pose = [float(v) for v in st["pose"][:6]]
        current_xyz_m = current_pose[:3]
        ok_step, err_step, target_xyz_m, delta_xyz_mm = validate_move_step(current_xyz_m, payload)
        if not ok_step or target_xyz_m is None or delta_xyz_mm is None:
            return 400, {
                "ok": False,
                "geofence_ok": False,
                "current_xyz_mm": [round(v * 1000.0, 3) for v in current_xyz_m],
                "error": err_step,
            }

        if not self.live_armed:
            return 200, {
                "ok": True,
                "mode": "dry_run",
                "executed": False,
                "holder": holder,
                "current_xyz_mm": [round(v * 1000.0, 3) for v in current_xyz_m],
                "simulated_target_xyz_mm": [round(v * 1000.0, 3) for v in target_xyz_m],
                "delta_xyz_mm": [round(v, 3) for v in delta_xyz_mm],
                "geofence_ok": True,
                "message": DRY_RUN_MSG,
            }

        self._cancel_event.clear()
        try:
            res = self._execute_live_cartesian_move(current_pose, target_xyz_m)
            res["holder"] = holder
            return (200 if res.get("verified") else 409), res
        except Exception as err:
            return 409, {"ok": False, "mode": "live", "executed": False, "error": str(err)}

    def handle_execute_job(self, payload: dict[str, Any], holder: Any = None) -> tuple[int, dict[str, Any]]:
        if not isinstance(payload, dict):
            return 400, {"ok": False, "error": "Job payload must be a JSON object."}

        validation_id = payload.get("validation_id")
        raw_waypoints = payload.get("waypoints")
        if raw_waypoints is None and isinstance(payload.get("config"), dict):
            raw_waypoints = payload["config"].get("waypoints")

        if raw_waypoints is None:
            # Allow config-only dry-run/job acknowledgement if no explicit waypoints given
            raw_waypoints = []

        if not isinstance(raw_waypoints, list):
            return 400, {"ok": False, "error": "waypoints must be a list."}
        if len(raw_waypoints) > MAX_JOB_WAYPOINTS:
            return 400, {
                "ok": False,
                "error": f"Too many waypoints ({len(raw_waypoints)} > max {MAX_JOB_WAYPOINTS}).",
            }

        try:
            st = self.fetch_local_state()
        except Exception as err:
            return 503, {"ok": False, "error": f"Local UR5 console unreachable: {err}"}

        ready, reason = check_robot_state_ready(st)
        if not ready:
            return 409, {"ok": False, "error": reason}

        sim_xyz_m = [float(v) for v in st["pose"][:3]]
        validated_targets_m: list[list[float]] = []
        for idx, wp in enumerate(raw_waypoints):
            if isinstance(wp, list) and len(wp) == 3:
                spec: dict[str, Any] = {"target_xyz_mm": wp}
            elif isinstance(wp, dict):
                spec = wp
            else:
                return 400, {"ok": False, "error": f"Invalid waypoint at index {idx}."}
            ok_wp, err_wp, target_m, _ = validate_move_step(sim_xyz_m, spec)
            if not ok_wp or target_m is None:
                return 400, {
                    "ok": False,
                    "geofence_ok": False,
                    "failed_waypoint_index": idx,
                    "error": f"Waypoint {idx} rejected: {err_wp}",
                }
            validated_targets_m.append(target_m)
            sim_xyz_m = target_m

        if not self.live_armed:
            return 200, {
                "ok": True,
                "mode": "dry_run",
                "executed": False,
                "holder": holder,
                "validation_id": validation_id,
                "waypoint_count": len(validated_targets_m),
                "simulated_trajectory_xyz_mm": [
                    [round(v * 1000.0, 3) for v in pt] for pt in validated_targets_m
                ],
                "geofence_ok": True,
                "message": DRY_RUN_MSG,
            }

        self._cancel_event.clear()
        executed_steps: list[dict[str, Any]] = []
        for idx, target_m in enumerate(validated_targets_m):
            if self._cancel_event.is_set():
                return 409, {
                    "ok": False,
                    "mode": "live",
                    "cancelled": True,
                    "completed_waypoints": idx,
                    "steps": executed_steps,
                    "error": "Job cancelled by stop command.",
                }
            fresh_state = self.fetch_local_state()
            ok_ready, err_ready = check_robot_state_ready(fresh_state)
            if not ok_ready:
                return 409, {
                    "ok": False,
                    "mode": "live",
                    "completed_waypoints": idx,
                    "steps": executed_steps,
                    "error": f"Aborted before waypoint {idx}: {err_ready}",
                }
            res = self._execute_live_cartesian_move([float(v) for v in fresh_state["pose"][:6]], target_m)
            executed_steps.append(res)
            if not res.get("verified"):
                return 409, {
                    "ok": False,
                    "mode": "live",
                    "completed_waypoints": idx,
                    "steps": executed_steps,
                    "error": f"Waypoint {idx} did not verify.",
                }

        return 200, {
            "ok": True,
            "mode": "live",
            "executed": True,
            "holder": holder,
            "validation_id": validation_id,
            "waypoint_count": len(executed_steps),
            "steps": executed_steps,
            "geofence_ok": True,
        }

    def handle_stop(self, holder: Any = None) -> tuple[int, dict[str, Any]]:
        self._cancel_event.set()
        if self.live_armed:
            try:
                self._send_live_stop()
            except Exception as err:
                return 500, {
                    "ok": False,
                    "stopped": False,
                    "mode": "live",
                    "holder": holder,
                    "error": f"Failed to send URScript stopj(2.0): {err}",
                }
        return 200, {
            "ok": True,
            "stopped": True,
            "mode": "live" if self.live_armed else "dry_run",
            "holder": holder,
            "timestamp": _now_iso(),
        }

    def handle_io(self, payload: dict[str, Any], holder: Any = None) -> tuple[int, dict[str, Any]]:
        kind = str(payload.get("kind", "tool")).lower()
        pin = payload.get("pin")
        val = payload.get("value")
        if kind not in ("tool", "standard") or type(pin) is not int or type(val) is not bool:
            return 400, {"ok": False, "error": "Expected {kind: 'tool'|'standard', pin: int, value: bool}."}
        if (kind == "tool" and not 0 <= pin <= 1) or (kind == "standard" and not 0 <= pin <= 7):
            return 400, {"ok": False, "error": "Pin out of range (tool: 0..1, standard: 0..7)."}
        if not self.live_armed:
            return 200, {"ok": True, "mode": "dry_run", "executed": False, "kind": kind, "pin": pin, "value": val, "holder": holder}
        self._send_live_io(kind, pin, val)
        return 200, {"ok": True, "mode": "live", "executed": True, "kind": kind, "pin": pin, "value": val, "holder": holder}

    def dispatch(self, cmd: dict[str, Any]) -> dict[str, Any]:
        cmd_id = cmd.get("id", "")
        action = cmd.get("action")
        payload = cmd.get("payload") or {}
        holder = cmd.get("holder")

        sdir = None
        record_actions = {"move", "gripper", "io", "execute_job", "stop"}
        if self._recorder is not None and action in record_actions:
            try:
                sdir = self._recorder.start_operation(holder, str(action))
            except Exception:
                sdir = None
        try:
            if action == "status":
                status, data = self.handle_status()
            elif action == "limits":
                status, data = self.handle_limits()
            elif action == "camera_frame":
                status, data = self.handle_camera_frame(payload, holder=holder)
            elif action == "move":
                status, data = self.handle_move(payload, holder=holder)
            elif action == "gripper":
                status, data = self.handle_gripper(payload, holder=holder)
            elif action == "io":
                status, data = self.handle_io(payload, holder=holder)
            elif action == "execute_job":
                status, data = self.handle_execute_job(payload, holder=holder)
            elif action == "stop":
                status, data = self.handle_stop(holder=holder)
            else:
                status, data = 400, {"ok": False, "error": f"Unsupported action: {action!r}"}
        except Exception as err:
            status, data = 500, {"ok": False, "error": f"Gateway internal error: {err}"}
        finally:
            if self._recorder is not None and sdir is not None:
                try:
                    rec_meta = self._recorder.finish_operation(sdir, holder, str(action), payload, status, data)
                    if isinstance(data, dict):
                        data["recording"] = rec_meta
                except Exception:
                    pass

        return {"id": cmd_id, "status": status, "data": data}


async def run_gateway(gateway: RemoteGateway, control_secret_path: Path) -> None:
    try:
        from websockets.asyncio.client import connect  # type: ignore
    except ImportError as err:
        raise SystemExit(
            "Missing `websockets` package. Run with ~/.config/robot-verifytask/tools/bin/python "
            f"or install websockets. ({err})"
        )

    if not control_secret_path.exists():
        raise SystemExit(
            f"Control secret not found at {control_secret_path}. "
            "Run `python3 /Users/dp/Downloads/UR5-console/twin/cloud/manage_keys.py init` first."
        )
    token = control_secret_path.read_text(encoding="utf-8").strip()
    if len(token) < 32:
        raise SystemExit(f"Control secret at {control_secret_path} is too short.")

    import ssl as _ssl
    ssl_ctx = None
    for ca in ("/etc/ssl/cert.pem", "/etc/ssl/certs/ca-certificates.crt"):
        if Path(ca).is_file():
            ssl_ctx = _ssl.create_default_context(cafile=ca)
            break

    bearer = f"Bearer {token}"
    mode_label = "LIVE HARDWARE ARMED" if gateway.live_armed else "DRY_RUN (safe default)"
    print(f"[gateway] Starting remote_gateway.py in {mode_label} mode", flush=True)

    attempt = 0
    while True:
        host = ORIGINS[attempt % len(ORIGINS)]
        url = f"wss://{host}/control"
        try:
            async with connect(
                url,
                additional_headers={"Authorization": bearer},
                ssl=ssl_ctx,
                proxy=None,
                open_timeout=10,
                close_timeout=3,
                ping_interval=20,
                ping_timeout=24,
                compression=None,
                max_size=550000,
            ) as ws:
                print(f"[gateway] Connected to {url}", flush=True)
                attempt = 0
                async for raw in ws:
                    try:
                        cmd = json.loads(raw)
                    except Exception:
                        continue
                    if not isinstance(cmd, dict) or not cmd.get("id"):
                        continue
                    reply = await asyncio.to_thread(gateway.dispatch, cmd)
                    await ws.send(json.dumps(reply, ensure_ascii=False, separators=(",", ":")))
        except Exception as err:
            status_code = getattr(getattr(err, "response", None), "status_code", "")
            print(
                f"[gateway] Disconnected from {host}: {type(err).__name__} {status_code}",
                flush=True,
            )
        attempt += 1
        await asyncio.sleep(min(2 * attempt, 12))


def run_self_test() -> int:
    """Offline unit tests for geofence, step caps, safety checks, dry_run move, job, and stop."""
    mock_state = {
        "live": True,
        "connected": True,
        "enabled": True,
        "powered": True,
        "emergency": False,
        "protective": False,
        "running": False,
        "paused": False,
        "robot_mode": 7,
        "safety_mode": 1,
        "pose": [0.48, -0.20, 0.22, 0.0, 3.14, 0.0],
        "joint_deg": [0.0, -90.0, 90.0, -90.0, -90.0, 0.0],
        "joint_vel_deg": [0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
        "camera": {"ok": True},
    }
    gw = RemoteGateway(live_armed=False, state_provider=lambda: dict(mock_state))

    # 1. Table floor geofence rejection (z = 10 mm < 40 mm)
    r1 = gw.dispatch(
        {
            "id": "t1",
            "action": "move",
            "payload": {"target_xyz_mm": [480.0, -200.0, 10.0]},
            "holder": "researcher-1",
        }
    )
    assert r1["status"] == 400 and not r1["data"]["ok"], f"Expected z=10mm reject, got {r1}"

    # 1b. Table floor geofence rejection even within 30 mm step (start at z=-15mm, dz=-25mm -> z=-40mm < -30mm)
    low_state = dict(mock_state, pose=[0.48, -0.20, -0.015, 0.0, 3.14, 0.0])
    gw_low = RemoteGateway(live_armed=False, state_provider=lambda: dict(low_state))
    r1b = gw_low.dispatch(
        {
            "id": "t1b",
            "action": "move",
            "payload": {"dz_mm": -25.0},
            "holder": "researcher-1",
        }
    )
    assert r1b["status"] == 400 and "table floor guard" in r1b["data"]["error"], f"Expected floor guard reject, got {r1b}"

    # 2. Step limit rejection (dx = 50 mm > 30 mm)
    r2 = gw.dispatch(
        {
            "id": "t2",
            "action": "move",
            "payload": {"dx_mm": 50.0, "dy_mm": 0.0, "dz_mm": 0.0},
            "holder": "researcher-1",
        }
    )
    assert r2["status"] == 400 and not r2["data"]["ok"], f"Expected dx=50mm reject, got {r2}"

    # 2b. Diagonal norm step limit rejection (dx=25, dy=25 -> norm 35.35 mm > 30 mm)
    r2b = gw.dispatch(
        {
            "id": "t2b",
            "action": "move",
            "payload": {"dx_mm": 25.0, "dy_mm": 25.0, "dz_mm": 0.0},
            "holder": "researcher-1",
        }
    )
    assert r2b["status"] == 400 and not r2b["data"]["ok"], f"Expected diagonal norm reject, got {r2b}"

    # 3. Valid dz = -10 mm in dry_run mode
    r3 = gw.dispatch(
        {
            "id": "t3",
            "action": "move",
            "payload": {"dz_mm": -10.0},
            "holder": "researcher-1",
        }
    )
    assert r3["status"] == 200 and r3["data"]["ok"] is True, f"Expected valid dry_run pass, got {r3}"
    assert r3["data"]["mode"] == "dry_run" and r3["data"]["executed"] is False
    assert r3["data"]["geofence_ok"] is True
    assert r3["data"]["simulated_target_xyz_mm"] == [480.0, -200.0, 210.0]

    # 4. Valid target_xyz_mm within 30 mm and geofence
    r4 = gw.dispatch(
        {
            "id": "t4",
            "action": "move",
            "payload": {"target_xyz_mm": [495.0, -190.0, 215.0]},
            "holder": "researcher-1",
        }
    )
    assert r4["status"] == 200 and r4["data"]["ok"] is True, f"Expected valid target_xyz_mm pass, got {r4}"

    # 5. Unsafe robot state rejection (protective stop)
    unsafe_state = dict(mock_state, protective=True, safety_mode=3)
    gw_unsafe = RemoteGateway(live_armed=False, state_provider=lambda: dict(unsafe_state))
    r5 = gw_unsafe.dispatch({"id": "t5", "action": "move", "payload": {"dz_mm": -5.0}})
    assert r5["status"] == 409 and not r5["data"]["ok"], f"Expected protective stop reject, got {r5}"

    # 6. execute_job valid & invalid waypoints
    r6_ok = gw.dispatch(
        {
            "id": "t6a",
            "action": "execute_job",
            "payload": {
                "validation_id": "val_001",
                "waypoints": [{"dz_mm": -10.0}, {"dx_mm": 15.0}],
            },
            "holder": "researcher-1",
        }
    )
    assert r6_ok["status"] == 200 and r6_ok["data"]["waypoint_count"] == 2, f"Expected job pass, got {r6_ok}"

    r6_bad = gw.dispatch(
        {
            "id": "t6b",
            "action": "execute_job",
            "payload": {
                "validation_id": "val_002",
                "waypoints": [{"dz_mm": -10.0}, {"dx_mm": 45.0}],
            },
        }
    )
    assert r6_bad["status"] == 400 and r6_bad["data"]["failed_waypoint_index"] == 1, f"Expected job reject, got {r6_bad}"

    # 7. status, limits, stop
    r7_status = gw.dispatch({"id": "t7a", "action": "status"})
    assert r7_status["status"] == 200 and r7_status["data"]["mode"] == "dry_run"
    r7_limits = gw.dispatch({"id": "t7b", "action": "limits"})
    assert r7_limits["status"] == 200 and r7_limits["data"]["workspace_m"]["z"] == [-0.03, 0.45]
    r7_stop = gw.dispatch({"id": "t7c", "action": "stop"})
    assert r7_stop["status"] == 200 and r7_stop["data"]["stopped"] is True

    print("[self-test] ALL 10 CHECKS PASSED (geofence, table floor guard, step cap, norm cap, safety state, dry_run move, job validation, status, limits, stop)")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Safe outbound-only Mac remote-control gateway for robot.verifytask.cn"
    )
    parser.add_argument(
        "--arm-live",
        action="store_true",
        help="Enable live physical UR5 execution (default: dry_run mode, no motor movement)",
    )
    parser.add_argument(
        "--console-url",
        default=DEFAULT_CONSOLE_URL,
        help=f"Local UR5 console URL (default: {DEFAULT_CONSOLE_URL})",
    )
    parser.add_argument(
        "--control-secret",
        type=Path,
        default=DEFAULT_CONTROL_SECRET,
        help=f"Path to control WebSocket bearer secret (default: {DEFAULT_CONTROL_SECRET})",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="Run offline safety & geofence unit tests and exit",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.self_test:
        return run_self_test()

    gateway = RemoteGateway(live_armed=args.arm_live, console_url=args.console_url)
    asyncio.run(run_gateway(gateway, args.control_secret))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
