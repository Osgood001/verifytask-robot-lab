"""Loopback only. The approved route list is also enforced by the outbound connector."""
import hmac
from http.server import ThreadingHTTPServer
import serve
from kin import ROOT

serve.ORIGIN = 'https://robot.verifytask.cn'
EDGE = (ROOT.parent / 'edge').read_text().strip()
assert len(EDGE) > 40
serve.files.update({
    '/scene.png': ROOT / 'output/scene.png',
    '/': ROOT / 'ui/site.html',
    '/panel.css': ROOT / 'ui/panel.css',
    '/feed.js': ROOT / 'ui/feed.js',
    '/report': ROOT / 'cloud/about.md',
})


class Site(serve.Handler):
    """Inherits POST /simulate, /simulate_full, /api/v1/sim/validate gated by X-Twin-Edge and Origin."""
    def local(self):
        return super().local() and hmac.compare_digest(
            self.headers.get('X-Twin-Edge', '').encode('latin1'), EDGE.encode()
        )

    def do_GET(self):
        if self.path.split('?', 1)[0] not in serve.files:
            return self.send({}, code=404)
        return super().do_GET()


if __name__ == '__main__':
    ThreadingHTTPServer(serve.ADDRESS, Site).serve_forever()
