"""Test the black/visible/stale cycle on an ephemeral loopback site only."""
from pathlib import Path
import sys,tempfile,secrets,tarfile,threading,subprocess,os
root=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as d:
    folder=Path(d)
    for k in ('edge','write'):
        (folder/k).write_text(secrets.token_urlsafe(42))
    with tarfile.open(root/'output/node.tgz') as arc:
        arc.extractall(folder/'app',filter='data')
    sys.path.insert(0,str(folder/'app'))
    import site_server as s
    class Test(s.Site):
        def local(self):
            return self.headers.get('Host')==self.server.expected
    server=s.ThreadingHTTPServer(('127.0.0.1',0),Test)
    server.expected='127.0.0.1:'+str(server.server_port)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    try:
        subprocess.run(['node','tests/relay_isolated.cjs',str(server.server_port)],cwd=root,
            env={**os.environ,'DUMMY_KEY':s.WRITE},check=True,timeout=35)
    finally:server.shutdown()
