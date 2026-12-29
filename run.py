"""Runs Stricks on this computer: checks for news and lines every 5 to 15 minutes and serves the app at http://localhost:8123"""
import functools, http.server, json, os, pathlib, subprocess, sys, threading, time, webbrowser
from datetime import datetime, timezone
ROOT = pathlib.Path(__file__).resolve().parent; env = {**os.environ, 'STRICKS_OUT': str(ROOT/'site/data'), 'PYTHONUTF8': '1'}; KEYS = ROOT/'keys.json'; soon = threading.Event(); HOME = {'http://localhost:8123', 'http://127.0.0.1:8123'}
def update():
    print(time.strftime('%I:%M %p'), 'Checking lines, injuries and prices...', flush=True); r = subprocess.run([sys.executable, '-W', 'ignore', '-m', 'engine.update'], cwd=ROOT, env=env); print(time.strftime('%I:%M %p'), 'Done.' if r.returncode == 0 else 'Update failed; the last good data is still showing.', flush=True)
def wait():
    """5 minutes when a game is close (that's when lineup news lands), 10 during the day, 15 overnight."""
    try:
        b = json.loads((ROOT/'site/data/board.json').read_text(encoding='utf-8')); now = datetime.now(timezone.utc); h = [(datetime.fromisoformat(g['start'].replace('Z', '+00:00')) - now).total_seconds()/3600 for s in b['sports'].values() for g in s['games'] if g['state'] == 'pre']
        if any(0 < x < 4 for x in h): return 300
    except Exception: pass
    return 900 if time.localtime().tm_hour < 7 else 600
class App(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
    def end_headers(self): self.send_header('Cache-Control', 'no-cache'); super().end_headers()
    def say(self, code, o): b = json.dumps(o).encode(); self.send_response(code); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_POST(self):
        # Only this page, on this computer, may save the key. The key is never sent back to the page.
        if self.path != '/api/key' or self.headers.get('Origin') not in HOME or self.headers.get('Host') not in {'localhost:8123', '127.0.0.1:8123'}: return self.say(403, dict(ok=False))
        try: k = str(json.loads(self.rfile.read(min(int(self.headers.get('Content-Length') or 0), 2000)))['key']).strip()
        except Exception: return self.say(400, dict(ok=False))
        if k and not (k.isalnum() and 16 <= len(k) <= 64): return self.say(400, dict(ok=False, error="That doesn't look like a key. Copy it again from the email."))
        KEYS.write_text(json.dumps(dict(odds=k) if k else {})); soon.set(); self.say(200, dict(ok=True))
if __name__ == '__main__':
    s = None
    try: s = http.server.ThreadingHTTPServer(('127.0.0.1', 8123), functools.partial(App, directory=str(ROOT/'site')))
    except OSError: print('Stricks is already running. Opening it.'); webbrowser.open('http://localhost:8123'); sys.exit()
    threading.Thread(target=s.serve_forever, daemon=True).start(); first = not (ROOT/'site/data/board.json').exists()
    if not first: webbrowser.open('http://localhost:8123')
    update(); print('Stricks is open at http://localhost:8123  (leave this window open)', flush=True)
    if first: webbrowser.open('http://localhost:8123')
    while True: soon.wait(wait()); soon.clear(); update()
