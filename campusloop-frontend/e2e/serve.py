import http.server, os, sys
ROOT = sys.argv[1]
class H(http.server.SimpleHTTPRequestHandler):
    def __init__(s, *a, **k): super().__init__(*a, directory=ROOT, **k)
    def send_error(s, code, message=None, explain=None):
        if code == 404:
            s.send_response(404); s.send_header("Content-Type","text/html"); s.end_headers()
            s.wfile.write(open(os.path.join(ROOT,"404.html"),"rb").read()); return
        super().send_error(code, message, explain)
    def log_message(s,*a): pass
http.server.ThreadingHTTPServer(("127.0.0.1", 3000), H).serve_forever()
