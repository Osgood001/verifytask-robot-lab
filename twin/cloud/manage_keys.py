#!/usr/bin/env python3
"""Local API key and control-channel secret manager for robot.verifytask.cn.

Registry: ~/.config/robot-verifytask/api_keys.json (mode 0600)
Control secret: ~/.config/robot-verifytask/control (mode 0600)
Distribution sheet (on init): /Users/dp/Downloads/UR5-console/API_KEYS_LOCAL.txt (mode 0600)
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import secrets
import sys
from pathlib import Path
from typing import Any

CONFIG_DIR = Path.home() / ".config" / "robot-verifytask"
KEYS_FILE = CONFIG_DIR / "api_keys.json"
CONTROL_FILE = CONFIG_DIR / "control"
DISTRIBUTION_FILE = Path("/Users/dp/Downloads/UR5-console/API_KEYS_LOCAL.txt")


def _now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).astimezone().isoformat(timespec="seconds")


def _ensure_config_dir() -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(CONFIG_DIR, 0o700)


def _write_secret_file(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    fd = os.open(str(tmp_path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, content.encode("utf-8"))
    finally:
        os.close(fd)
    os.chmod(tmp_path, 0o600)
    os.replace(tmp_path, path)
    os.chmod(path, 0o600)


def ensure_control_secret() -> bool:
    """Ensure ~/.config/robot-verifytask/control exists with mode 0600 and 48+ char token.

    Returns True if newly created, False if already present.
    """
    _ensure_config_dir()
    if CONTROL_FILE.exists():
        existing = CONTROL_FILE.read_text(encoding="utf-8").strip()
        if len(existing) >= 48:
            os.chmod(CONTROL_FILE, 0o600)
            return False
    token = secrets.token_urlsafe(42)  # 56 URL-safe characters
    _write_secret_file(CONTROL_FILE, token + "\n")
    return True


def _load_registry() -> dict[str, Any]:
    if not KEYS_FILE.exists():
        return {"version": 1, "keys": []}
    data = json.loads(KEYS_FILE.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("keys"), list):
        raise ValueError(f"Invalid key registry format in {KEYS_FILE}")
    return data


def _save_registry(data: dict[str, Any]) -> None:
    _ensure_config_dir()
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    _write_secret_file(KEYS_FILE, text)


def _hash_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def _generate_key_entry(
    label: str,
    role: str,
    lease_min: int,
    daily_min: int,
    existing_ids: set[str],
) -> tuple[dict[str, Any], str]:
    if role not in ("operator", "admin"):
        raise ValueError("role must be 'operator' or 'admin'")
    if lease_min <= 0 or daily_min <= 0:
        raise ValueError("lease-min and daily-min must be positive integers")

    while True:
        short_hex = secrets.token_hex(4)
        key_id = f"rvt_{short_hex}"
        if key_id not in existing_ids:
            break

    secret_part = secrets.token_urlsafe(18)  # exactly 24 URL-safe chars, no padding
    raw_key = f"{key_id}_{secret_part}"
    entry = {
        "id": key_id,
        "label": label,
        "role": role,
        "hash": _hash_key(raw_key),
        "lease_sec": int(lease_min) * 60,
        "daily_sec": int(daily_min) * 60,
        "active": True,
        "created_at": _now_iso(),
        "revoked_at": None,
    }
    return entry, raw_key


def _write_distribution_sheet(created: list[tuple[dict[str, Any], str]]) -> None:
    lines = [
        "# robot.verifytask.cn 本地 API Key 分发单（机密，切勿上传至云端或公开仓库）",
        f"# 生成时间: {_now_iso()}",
        "# 使用方式: 在 HTTP 请求头中添加 `Authorization: Bearer <API_KEY>` 或 `X-API-Key: <API_KEY>`",
        "# 接口文档: /Users/dp/Downloads/UR5-console/twin/cloud/API_GUIDE.md",
        "",
    ]
    for entry, raw_key in created:
        lease_min = entry["lease_sec"] // 60
        daily_min = entry["daily_sec"] // 60
        lines.extend(
            [
                f"[{entry['label']}]",
                f"  Key ID    : {entry['id']}",
                f"  Role      : {entry['role']}",
                f"  Quota     : 单次独占租约 {lease_min} 分钟 / 每日配额 {daily_min} 分钟",
                f"  API Key   : {raw_key}",
                "",
            ]
        )
    _write_secret_file(DISTRIBUTION_FILE, "\n".join(lines))


def cmd_init(_args: argparse.Namespace) -> int:
    control_created = ensure_control_secret()
    if control_created:
        print(f"[ok] Created control secret: {CONTROL_FILE} (mode 0600)")
    else:
        print(f"[ok] Control secret already exists: {CONTROL_FILE} (mode 0600)")

    if KEYS_FILE.exists():
        reg = _load_registry()
        os.chmod(KEYS_FILE, 0o600)
        print(f"[ok] Key registry already exists: {KEYS_FILE} ({len(reg['keys'])} keys; unchanged)")
        return 0

    initial_specs = [
        ("admin", "admin", 10, 120),
        ("researcher-1", "operator", 10, 30),
        ("researcher-2", "operator", 10, 30),
    ]
    existing_ids: set[str] = set()
    entries: list[dict[str, Any]] = []
    created: list[tuple[dict[str, Any], str]] = []
    for label, role, lease_min, daily_min in initial_specs:
        entry, raw_key = _generate_key_entry(label, role, lease_min, daily_min, existing_ids)
        existing_ids.add(entry["id"])
        entries.append(entry)
        created.append((entry, raw_key))

    _save_registry({"version": 1, "keys": entries})
    _write_distribution_sheet(created)

    print(f"[ok] Created key registry: {KEYS_FILE} (mode 0600)")
    print(f"[ok] Wrote local distribution sheet: {DISTRIBUTION_FILE} (mode 0600)")
    for entry, _ in created:
        print(
            f"  - {entry['id']}  label={entry['label']}  role={entry['role']}  "
            f"lease={entry['lease_sec'] // 60}m  daily={entry['daily_sec'] // 60}m"
        )
    return 0


def cmd_create(args: argparse.Namespace) -> int:
    ensure_control_secret()
    reg = _load_registry()
    existing_ids = {k["id"] for k in reg["keys"]}
    entry, raw_key = _generate_key_entry(
        label=args.name.strip(),
        role=args.role,
        lease_min=args.lease_min,
        daily_min=args.daily_min,
        existing_ids=existing_ids,
    )
    reg["keys"].append(entry)
    _save_registry(reg)
    print(f"Created key {entry['id']} (label={entry['label']}, role={entry['role']})")
    print(f"Quota: lease={args.lease_min} min, daily={args.daily_min} min")
    print(f"API Key (shown once, store securely): {raw_key}")
    return 0


def cmd_list(_args: argparse.Namespace) -> int:
    if not KEYS_FILE.exists():
        print(f"No key registry found at {KEYS_FILE}. Run `init` first.", file=sys.stderr)
        return 1
    reg = _load_registry()
    keys = reg["keys"]
    if not keys:
        print("(no keys)")
        return 0
    header = f"{'KEY ID':<14} {'LABEL':<18} {'ROLE':<10} {'LEASE':<8} {'DAILY':<8} {'STATUS':<10} {'CREATED AT'}"
    print(header)
    print("-" * len(header))
    for k in keys:
        status = "active" if k.get("active", True) else "revoked"
        lease_m = f"{int(k.get('lease_sec', 0)) // 60}m"
        daily_m = f"{int(k.get('daily_sec', 0)) // 60}m"
        print(
            f"{k['id']:<14} {k['label']:<18} {k['role']:<10} {lease_m:<8} {daily_m:<8} "
            f"{status:<10} {k.get('created_at', '-')}"
        )
    return 0


def cmd_revoke(args: argparse.Namespace) -> int:
    if not KEYS_FILE.exists():
        print(f"No key registry found at {KEYS_FILE}.", file=sys.stderr)
        return 1
    reg = _load_registry()
    target = args.key_id.strip()
    matched = None
    for k in reg["keys"]:
        if k["id"] == target:
            matched = k
            break
    if matched is None:
        print(f"Key ID not found: {target}", file=sys.stderr)
        return 1
    if not matched.get("active", True):
        print(f"Key {target} ({matched['label']}) is already revoked.")
        return 0
    matched["active"] = False
    matched["revoked_at"] = _now_iso()
    _save_registry(reg)
    print(f"Revoked key {target} ({matched['label']}). Re-deploy Worker to propagate revocation.")
    return 0


def cmd_export_public(_args: argparse.Namespace) -> int:
    if not KEYS_FILE.exists():
        print("[]")
        return 0
    reg = _load_registry()
    exported = [
        {
            "id": k["id"],
            "label": k["label"],
            "role": k["role"],
            "hash": k["hash"],
            "lease_sec": int(k["lease_sec"]),
            "daily_sec": int(k["daily_sec"]),
        }
        for k in reg["keys"]
        if k.get("active", True)
    ]
    print(json.dumps(exported, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Manage local API keys and control secret for robot.verifytask.cn"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Initialize control secret and default API keys")
    p_init.set_defaults(func=cmd_init)

    p_create = sub.add_parser("create", help="Generate and register a new API key")
    p_create.add_argument("--name", required=True, help="Human-readable label for the key")
    p_create.add_argument(
        "--role",
        choices=("operator", "admin"),
        default="operator",
        help="Key role (default: operator)",
    )
    p_create.add_argument(
        "--lease-min",
        type=int,
        default=10,
        help="Single exclusive lease duration in minutes (default: 10)",
    )
    p_create.add_argument(
        "--daily-min",
        type=int,
        default=30,
        help="Daily cumulative lease quota in minutes (default: 30)",
    )
    p_create.set_defaults(func=cmd_create)

    p_list = sub.add_parser("list", help="List all API keys (without raw secrets)")
    p_list.set_defaults(func=cmd_list)

    p_revoke = sub.add_parser("revoke", help="Revoke an API key by key ID")
    p_revoke.add_argument("key_id", help="Key ID (e.g. rvt_a1b2c3d4)")
    p_revoke.set_defaults(func=cmd_revoke)

    p_export = sub.add_parser(
        "export-public",
        help="Export active key hashes and quotas as JSON (safe for Cloudflare Worker)",
    )
    p_export.set_defaults(func=cmd_export_public)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
