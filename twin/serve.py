"""Local simulation server. No motion endpoint. Only read the fixed local /state."""
import datetime, mimetypes, threading, urllib.request, math
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from simulate import ROOT, defaults, trial
from rehearsal import run_full_cycle, FULL_CYCLE_DEFAULTS
from kin import check, np, json

ADDRESS = ('127.0.0.1', 8766)
ORIGIN = 'http://127.0.0.1:8766'
running = threading.Lock()
ranges = {
    'x': (385, 568), 'y': (-280, -85), 'height': (18, 60),
    'dx': (-25, 25), 'dy': (-25, 25), 'friction': (.03, 1.2),
    'mass': (15, 95), 'close': (60, 105), 'lift': (40, 135), 'yaw': (0, 120)
}
full_ranges = {
    'amp': (4.0, 18.0),
    'hz': (2.0, 5.0),
    'close': (70.0, 96.0),
    'friction': (0.2, 1.1),
    'mass': (15.0, 80.0),
    'offset_mm': (-8.0, 8.0),
    'max_force': (4.0, 20.0),
}
GEOFENCE = {'x': (300.0, 680.0), 'y': (-420.0, 50.0), 'z': (20.0, 450.0)}

# Serve only the UI, meshes and machine-readable simulation inputs/outputs.
files = {
    '/sweep': ROOT / 'output/perturbations.json',
    '/video.mp4': ROOT / 'output/simulation.mp4',
    '/still.png': ROOT / 'output/view0.png',
    '/': ROOT / 'ui/index.html',
    '/app.js': ROOT / 'ui/app.js',
    '/style.css': ROOT / 'ui/style.css',
    '/info': ROOT / 'model/info.json',
    '/default': ROOT / 'output/default.json',
    '/validation': ROOT / 'output/validation.json',
    '/model/scene.xml': ROOT / 'model/scene.xml',
    '/report': ROOT / 'README.md',
}
files.update({
    '/board': ROOT / 'ui/board.html',
    '/board.json': ROOT / 'output/board.json',
    '/board.png': ROOT / 'output/board.png',
    '/cycles': ROOT / 'output/cycles.json',
})
for path in (ROOT / 'output').glob('cycle_*.json'):
    files['/' + path.stem] = path
for folder, pattern in [('assets', '*.dae'), ('assets', '*.stl'), ('ui', '**/*.js')]:
    for f in (ROOT / folder).glob(pattern):
        if f.is_file():
            files['/' + f.relative_to(ROOT).as_posix()] = f


def _is_num(v):
    return type(v) in (int, float) and math.isfinite(v)


def validate_full_config(data):
    if type(data) is not dict:
        raise ValueError('配置必须为对象')
    allowed = set(full_ranges) | {'guide', 'axis'}
    if set(data) - allowed:
        raise ValueError('包含不支持的参数')
    cfg = {}
    for k, v in data.items():
        if k == 'guide':
            if type(v) is not bool:
                raise ValueError('guide 必须为布尔值')
            cfg[k] = v
        elif k == 'axis':
            if type(v) is not int or v not in (0, 1):
                raise ValueError('axis 必须为 0 或 1')
            cfg[k] = v
        else:
            lo, hi = full_ranges[k]
            if not _is_num(v) or not (lo <= float(v) <= hi):
                raise ValueError(f'{k} 超出范围 [{lo}, {hi}]')
            cfg[k] = float(v)
    return cfg


def validate_waypoints(waypoints):
    if type(waypoints) is not list or not (1 <= len(waypoints) <= 200):
        raise ValueError('waypoints 必须为 1..200 个点位列表')
    violations = []
    for idx, wp in enumerate(waypoints):
        if type(wp) is not dict:
            raise ValueError(f'waypoint[{idx}] 必须为对象')
        for axis in ('x', 'y', 'z'):
            if axis not in wp or not _is_num(wp[axis]):
                raise ValueError(f'waypoint[{idx}].{axis} 缺失或非有限数值')
            val = float(wp[axis])
            lo, hi = GEOFENCE[axis]
            if not (lo <= val <= hi):
                violations.append(dict(index=idx, axis=axis, value=val, range=[lo, hi]))
        if 'gripper' in wp and wp['gripper'] is not None:
            if not _is_num(wp['gripper']) or not (0.0 <= float(wp['gripper']) <= 120.0):
                violations.append(dict(index=idx, axis='gripper', value=wp['gripper'], range=[0.0, 120.0]))
    return violations


class Handler(BaseHTTPRequestHandler):
    def send(self, data, typ='application/json', code=200):
        if not isinstance(data, bytes):
            data = json.dumps(data, allow_nan=False, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header('Content-Type', typ)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'private,max-age=1800' if self.path.endswith(('.dae', '.stl', '.min.js')) else 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; form-action 'none'")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def local(self):
        return self.headers.get('Host') == '127.0.0.1:8766'

    def _read_json(self, max_bytes=1024):
        n = int(self.headers['Content-Length'])
        if not 0 < n <= max_bytes:
            raise ValueError('请求体大小超限')
        return json.loads(self.rfile.read(n))

    def _json_content_type(self):
        ct = (self.headers.get('Content-Type') or '').split(';', 1)[0].strip().lower()
        return ct == 'application/json'

    def do_GET(self):
        if not self.local():
            return self.send({}, code=403)
        path = self.path.split('?')[0]
        if path == '/measured':
            try:
                with urllib.request.urlopen('http://127.0.0.1:8765/state', timeout=.65) as f:
                    s = json.load(f)
                if not s['live'] or not s.get('pose'):
                    raise ValueError()
                q = np.deg2rad(s['joint_deg'])
                return self.send(dict(q=q.tolist(), pose=s['pose'], time=s['received_at'], offset=s['tcp_offset'], metrics=check(q, s['pose'])))
            except Exception:
                return self.send({'offline': True})
        f = files.get(path)
        if not f or not f.is_file():
            return self.send({}, code=404)
        typ = {'.js': 'text/javascript', '.md': 'text/plain; charset=utf-8', '.json': 'application/json'}.get(
            f.suffix, mimetypes.guess_type(str(f))[0] or 'application/octet-stream'
        )
        self.send(f.read_bytes(), typ)

    def do_POST(self):
        path = self.path.split('?', 1)[0]
        origin = self.headers.get('Origin')
        if not self.local() or not self._json_content_type():
            return self.send({}, code=403)
        if path in ('/simulate', '/simulate_full'):
            if origin != ORIGIN:
                return self.send({}, code=403)
        elif path == '/api/v1/sim/validate':
            if origin is not None and origin != ORIGIN:
                return self.send({}, code=403)
        else:
            return self.send({}, code=403)

        if path == '/simulate':
            try:
                data = self._read_json(1024)
                if type(data) is not dict or set(data) - set(ranges):
                    raise ValueError()
                for k, v in data.items():
                    if not _is_num(v) or not ranges[k][0] <= v <= ranges[k][1]:
                        raise ValueError()
            except (ValueError, TypeError, OverflowError):
                return self.send({'error': '参数超出仿真范围'}, code=400)
            if not running.acquire(False):
                return self.send({'error': '另一组仿真正在计算'}, code=409)
            try:
                self.send(trial(data))
            except Exception as exc:
                print('Simulation failed', repr(exc), flush=True)
                self.send({'error': '当前参数无可用解，请调整场景或抓取位置'}, code=422)
            finally:
                running.release()
            return

        if path == '/simulate_full':
            try:
                data = self._read_json(2048)
                cfg = validate_full_config(data)
            except (ValueError, TypeError, OverflowError) as exc:
                return self.send({'error': f'参数超出仿真范围: {exc}'}, code=400)
            if not running.acquire(False):
                return self.send({'error': '另一组仿真正在计算'}, code=409)
            try:
                self.send(run_full_cycle(cfg, save=True))
            except Exception as exc:
                print('Full-cycle simulation failed', repr(exc), flush=True)
                self.send({'error': '全流程仿真无可用解，请调整振幅、频率或夹持参数'}, code=422)
            finally:
                running.release()
            return

        if path == '/api/v1/sim/validate':
            try:
                data = self._read_json(16384)
                if type(data) is not dict:
                    raise ValueError('请求体必须为 JSON 对象')
                has_wp = 'waypoints' in data and data['waypoints'] is not None
                full_cfg_raw = data.get('full_cycle') if 'full_cycle' in data else data.get('config')
                has_cfg = full_cfg_raw is not None
                if not has_wp and not has_cfg:
                    raise ValueError('请提供 full_cycle 配置或 waypoints 列表')
                violations = validate_waypoints(data['waypoints']) if has_wp else []
                cfg = validate_full_config(full_cfg_raw) if has_cfg else None
            except (ValueError, TypeError, OverflowError) as exc:
                return self.send({'error': f'校验参数非法: {exc}'}, code=400)

            checked_at = datetime.datetime.now(datetime.timezone.utc).isoformat()
            geofence_ok = len(violations) == 0
            sim_summary = None
            if cfg is not None:
                if not running.acquire(False):
                    return self.send({'error': '另一组仿真正在计算'}, code=409)
                try:
                    res = run_full_cycle(cfg, save=False)
                    sim_summary = res['summary']
                except Exception as exc:
                    print('Validate simulation failed', repr(exc), flush=True)
                    return self.send({'error': '全流程仿真校验失败'}, code=422)
                finally:
                    running.release()

            if sim_summary is not None:
                safe = bool(geofence_ok and sim_summary['safe'])
                passed = bool(geofence_ok and sim_summary['success'])
                summary = dict(sim_summary, geofenceOk=geofence_ok, geofenceViolations=violations)
            else:
                safe = geofence_ok
                passed = geofence_ok
                summary = dict(
                    geofenceOk=geofence_ok,
                    waypointCount=len(data['waypoints']),
                    geofenceViolations=violations,
                    reason='' if geofence_ok else '点位超出工作空间安全围栏',
                )
            self.send(dict(passed=passed, safe=safe, summary=summary, checked_at=checked_at))
            return

    def log_message(self, *args):
        pass


if __name__ == '__main__':
    print('Simulation only', ORIGIN, flush=True)
    ThreadingHTTPServer(ADDRESS, Handler).serve_forever()
