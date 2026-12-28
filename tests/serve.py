"""Local stand-in for Cloudflare Pages: clean URLs plus the real site/_headers.
Run: python tests/serve.py [port]"""
import http.server, os, sys
SITE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'site')

def global_headers():
    out, on = [], False
    for line in open(os.path.join(SITE, '_headers'), encoding='utf-8'):
        if line.startswith('#') or not line.strip():
            continue
        if not line[0].isspace():
            on = line.strip() == '/*'
        elif on:
            out.append(tuple(x.strip() for x in line.split(':', 1)))
    return out

class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=SITE, **k)
    def translate_path(self, path):
        full = super().translate_path(path)
        if os.path.isdir(full):
            return os.path.join(full, 'index.html')
        if not os.path.exists(full) and os.path.exists(full + '.html'):
            return full + '.html'
        return full
    def end_headers(self):
        for k, v in global_headers():
            self.send_header(k, v)
        self.send_header('Cache-Control', 'no-store')
        super().end_headers()
    def log_message(self, *a):
        pass

def make(port=0):
    return http.server.ThreadingHTTPServer(('127.0.0.1', port), Handler)

if __name__ == '__main__':
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8791
    print(f'http://localhost:{port}')
    make(port).serve_forever()
