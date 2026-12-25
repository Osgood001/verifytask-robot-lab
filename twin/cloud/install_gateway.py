"""Install the local UR5 remote control safety gateway (dry_run by default) as a macOS LaunchAgent."""
import argparse
import os
import plistlib
import subprocess
from pathlib import Path

home = Path.home()
root = Path(__file__).resolve().parents[1]
log_dir = home / 'Library' / 'Application Support' / 'VerifyTaskRobot'
log_dir.mkdir(parents=True, mode=0o700, exist_ok=True)

parser = argparse.ArgumentParser()
parser.add_argument('--arm-live', action='store_true', help='Enable real hardware execution (use only with physical E-stop supervision)')
args = parser.parse_args()

py = home / '.config/robot-verifytask/tools/bin/python'
assert py.is_file(), f'Missing python with websockets: {py}'
assert (home / '.config/robot-verifytask/control').is_file(), 'Run manage_keys.py init first'

script = root / 'cloud/remote_gateway.py'
assert script.is_file(), f'Missing {script}'

label = 'cn.verifytask.robot.gateway'
spec = home / 'Library/LaunchAgents' / (label + '.plist')
spec.parent.mkdir(exist_ok=True, parents=True)

cmd = [str(py), '-u', str(script)]
if args.arm_live:
    cmd.append('--arm-live')

params = dict(
    Label=label,
    ProgramArguments=cmd,
    WorkingDirectory=str(root.parent),
    RunAtLoad=True,
    KeepAlive=True,
    ThrottleInterval=10,
    ProcessType='Background',
    StandardOutPath=str(log_dir / 'gateway.log'),
    StandardErrorPath=str(log_dir / 'gateway.err.log'),
    EnvironmentVariables={
        'HOME': str(home),
        'PATH': '/usr/bin:/bin:/usr/sbin:/sbin:/usr/local/bin',
    },
)
target = f'gui/{os.getuid()}'
if spec.exists():
    subprocess.run(['launchctl', 'bootout', f'{target}/{label}'], capture_output=True)
spec.write_bytes(plistlib.dumps(params))
subprocess.run(['launchctl', 'bootstrap', target, str(spec)], check=True)
print(f'Installed {label} (mode={"LIVE" if args.arm_live else "dry_run"})')
