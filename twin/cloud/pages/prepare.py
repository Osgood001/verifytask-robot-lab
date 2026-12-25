"""Build the ultra-lightweight edge-served Pages front end (~260 KB gzipped total)."""
from pathlib import Path
import base64, hashlib, json, shutil

here = Path(__file__).resolve().parent
root = here.parents[1]
public = here / 'public'
keys = Path.home() / '.config/robot-verifytask'

def fingerprint(s): return hashlib.sha256(s.encode()).hexdigest()
def read(k): return (keys / k).read_text().strip()
def read_opt(k):
    p = keys / k
    return p.read_text().strip() if p.exists() else ''

fp = {
    'view': fingerprint('Basic ' + base64.b64encode(('lab:' + read('read')).encode()).decode()),
    'bridge': fingerprint('Bearer ' + read('bridge')),
    'push': fingerprint('Bearer ' + read('write')),
    'control': fingerprint('Bearer ' + read_opt('control')) if read_opt('control') else '',
}

api_keys = []
ak_path = keys / 'api_keys.json'
if ak_path.exists():
    raw = json.loads(ak_path.read_text())
    items = raw.get('keys', raw) if isinstance(raw, dict) else raw
    for item in items:
        if item.get('active', True) and not item.get('revoked', False) and item.get('hash'):
            api_keys.append({
                'id': item['id'],
                'label': item.get('label', item['id']),
                'role': item.get('role', 'operator'),
                'hash': item['hash'],
                'lease_sec': int(item.get('lease_sec', 600)),
                'daily_sec': int(item.get('daily_sec', 1800)),
            })

if public.exists():
    shutil.rmtree(public)
public.mkdir(parents=True)

def put_static(rel_path, src):
    dst = public / 'static' / rel_path
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)

# Clean unified UI + exact 14s Isaac Sim DiceRegrip playback JSON (76 KB raw / 10.5 KB gzip!)
def short_hash(p): return hashlib.sha256(p.read_bytes()).hexdigest()[:8]
v_css = short_hash(root / 'ui/lab.css')
v_js = short_hash(root / 'ui/lab.js')
v_feed = short_hash(root / 'ui/feed.js')
html_src = (root / 'ui/lab.html').read_text(encoding='utf-8')
html_src = html_src.replace('/lab.css', f'/lab.css?v={v_css}').replace('/lab.js', f'/lab.js?v={v_js}').replace('/feed.js', f'/feed.js?v={v_feed}')
(public / 'static').mkdir(parents=True, exist_ok=True)
(public / 'static/index.html').write_text(html_src, encoding='utf-8')
put_static('lab.css', root / 'ui/lab.css')
put_static('lab.js', root / 'ui/lab.js')
put_static('feed.js', root / 'ui/feed.js')
put_static('scene.png', root / 'output/scene.png')
put_static('regrip_playback.json', root / 'output/regrip_playback.json')
put_static('real_scene_layout.json', root / 'output/real_scene_layout.json')
put_static('info.json', root / 'model/info.json')

# Only 3 minimal Three.js modules (zero DAE, zero STL, zero MP4!)
for rel in [
    'ui/build/three.module.min.js',
    'ui/examples/jsm/controls/OrbitControls.js',
    'ui/examples/jsm/RoundedBoxGeometry.js',
    'ui/LICENSE',
]:
    src = root / rel
    if src.is_file():
        dst = public / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)

worker_src = (here / 'entry.js').read_text().replace('__FINGERPRINTS__', json.dumps(fp)).replace('__API_KEYS__', json.dumps(api_keys))
(public / '_worker.js').write_text(worker_src)
(public / '_routes.json').write_text(json.dumps({'version': 1, 'include': ['/*'], 'exclude': []}))

total_bytes = sum(p.stat().st_size for p in public.rglob('*') if p.is_file())
file_count = sum(1 for p in public.rglob('*') if p.is_file())
print(f'{file_count} edge files, total {total_bytes/1024:.1f} KB raw, {len(api_keys)} active API keys')
