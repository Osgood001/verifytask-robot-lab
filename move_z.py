"""Operator-confirmed, single base-Z linear movement over the lab SSH route."""
import argparse
import fcntl
from pathlib import Path
import math
import time
import json
import ur5

def ready(state):
    return (
        state['connected'] and state['enabled'] and state['powered']
        and not state['emergency'] and not state['protective']
        and not state['running'] and not state['paused']
        and state['robot_mode'] == 7 and state['safety_mode'] == 1
        and max(abs(v) for v in state['joint_vel_deg']) < 0.02
    )

def pose_literal(values):
    return 'p[' + ','.join(f'{value:.9f}' for value in values) + ']'

def move_down(distance_mm, expected_start):
    if not math.isfinite(distance_mm) or not 0 < distance_mm <= 60:
        raise ValueError('Distance must be in (0, 60] mm.')
    with Path(__file__).with_name('.motion.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError('Another motion is already in progress.') from None
        return _move_down(distance_mm, expected_start)

def _move_down(distance_mm, expected_start):
    monitor = ur5.connect(30012)
    control = None
    try:
        stream = ur5.states(monitor, time.monotonic() + 50)
        recent = []
        for state in stream:
            recent.append(state)
            if len(recent) >= 6:
                break
        if len(recent) != 6 or not all(ready(state) for state in recent):
            raise RuntimeError('Robot not confirmed connected, stationary, normal and idle.')
        control = ur5.connect(30002)
        state = next(ur5.states(control, time.monotonic() + 7), None)
        if state is None or not ready(state):
            raise RuntimeError('Motion interface preflight failed.')
        live = next(stream, None)
        if live is None or not ready(live):
            raise RuntimeError('Read-only channel preflight failed.')
        start = state['pose']
        if math.dist(start[:3], live['pose'][:3]) > 0.001:
            raise RuntimeError('State mismatch.')
        if math.dist(start[:3], expected_start[:3]) > 0.001 or math.dist(start[3:], expected_start[3:]) > 0.01:
            raise RuntimeError('Robot position changed after operator confirmation.')
        target = start.copy()
        target[2] -= distance_mm / 1000
        script = f"""def operator_single_down():
  start_pose = {pose_literal(start)}
  target_pose = {pose_literal(target)}
  path_ok = True
  step = 1
  while step <= {math.ceil(distance_mm / 5)}:
    check_pose = p[start_pose[0], start_pose[1], start_pose[2] - {distance_mm / 1000:.9f} * step / {math.ceil(distance_mm / 5)}, start_pose[3], start_pose[4], start_pose[5]]
    if not is_within_safety_limits(check_pose):
      path_ok = False
    end
    step = step + 1
  end
  if path_ok and pose_dist(get_actual_tcp_pose(), start_pose) < 0.001 and norm(get_actual_tcp_speed()) < 0.001 and is_within_safety_limits(target_pose):
    movel(target_pose, a=0.05, v=0.01, r=0)
  end
end
"""
        print(f'Z {start[2]*1000:.3f} -> {target[2]*1000:.3f} mm', flush=True)
        control.stdin.write(script.encode('ascii'))
        control.stdin.flush()
        print('Single motion program submitted. No automatic retry.', flush=True)
        stable = 0
        started = False
        last = None
        for state in stream:
            last = state
            if state['emergency'] or state['protective'] or state['safety_mode'] != 1:
                print('Safety state changed. No further commands.')
                break
            delta = (state['pose'][2] - start[2]) * 1000
            error = math.dist(state['pose'][:3], target[:3]) * 1000
            started = started or abs(delta) > 0.5 or state['running']
            if not state['running'] and error < 0.5 and max(abs(v) for v in state['joint_vel_deg']) < 0.02:
                stable += 1
                if stable >= 5:
                    break
            else:
                stable = 0
            if started and not state['running'] and abs(delta) > 0.5 and error >= 0.5:
                break
        if last is None:
            raise RuntimeError('Outcome unavailable. Check robot locally before any new movement.')
        result = {
            'final_xyz_mm': [round(v*1000, 3) for v in last['pose'][:3]],
            'delta_xyz_mm': [round((last['pose'][i]-start[i])*1000,3) for i in range(3)],
            'verified': stable >= 5,
            'safety_mode': last['safety_mode'],
            'running': last['running'],
        }
        print(json.dumps(result, indent=2))
        if not result['verified']:
            raise RuntimeError('Target not verified. Inspect locally before any new command.')
        return result
    finally:
        if control:
            ur5.close(control)
        ur5.close(monitor)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--distance-mm', type=float, required=True, help='Downward distance, 0 < distance <= 60 mm')
    args = parser.parse_args()
    if not math.isfinite(args.distance_mm) or not 0 < args.distance_mm <= 60:
        parser.error('Distance must be greater than 0 and at most 60 mm.')
    monitor = ur5.connect(30012)
    try:
        state = next(ur5.states(monitor, time.monotonic() + 8), None)
    finally:
        ur5.close(monitor)
    if state is None or not ready(state):
        raise SystemExit('Robot not confirmed normal, powered, enabled, stationary and idle.')
    z = state['pose'][2] * 1000
    print(f'Current Z: {z:.3f} mm; target Z: {z-args.distance_mm:.3f} mm.')
    print('Confirm base +Z is up, whole path clear, operator present at physical E-stop.')
    try:
        confirmation = input('Type MOVE to execute once: ').strip()
    except EOFError:
        confirmation = ''
    if confirmation != 'MOVE':
        raise SystemExit('Cancelled. No motion command sent.')
    move_down(args.distance_mm, state['pose'])

if __name__ == '__main__':
    main()
