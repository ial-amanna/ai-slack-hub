"""Draws the usage page and serves it on a private Unix socket (no network port)."""
import html, os, socketserver, time
from http.server import BaseHTTPRequestHandler

STYLE = """
:root{color-scheme:light;--page:#f5f5f5;--card:#fff;--ink:#191919;--soft:#666;--line:#257de0;--track:#cce3fd;--grid:#e4e4e4}
@media(prefers-color-scheme:dark){:root{color-scheme:dark;--page:#101010;--card:#191919;--ink:#efefef;--soft:#9c9c9c;--line:#338ced;--track:#0e3d7e;--grid:#333}}
*{box-sizing:border-box}body{margin:0;padding:24px 16px;background:var(--page);color:var(--ink);font:16px/1.45 system-ui,sans-serif}
main{max-width:720px;margin:auto}h1{font-size:22px;margin:0}h2{font-size:17px;margin:0 0 12px}
section{background:var(--card);border-radius:10px;padding:18px;margin:14px 0}.soft{color:var(--soft);font-size:14px;margin:4px 0 0}
.row{display:grid;grid-template-columns:72px 1fr 84px;gap:4px 12px;align-items:center;margin:8px 0}.row b{text-align:right;font-variant-numeric:tabular-nums}
.row .soft{grid-column:2/4;margin:0}.track{height:10px;border-radius:4px;background:var(--track);overflow:hidden}
.fill{height:100%;border-radius:0 4px 4px 0;background:var(--line)}svg{display:block;width:100%;height:auto;margin-top:12px}
svg text{fill:var(--soft);font-size:11px}
"""

def chart(points):
    """Share of the weekly limit left over the last 7 days. points = [(time, percent)]"""
    now, start = time.time(), time.time() - 7 * 86400
    pts = [(t, v) for t, v in points if t >= start]
    if len(pts) < 2: return '<p class="soft">The 7-day history starts filling in from now.</p>'
    x, y = lambda t: 34 + 600 * (t - start) / (now - start), lambda v: 10 + 80 * (100 - v) / 100
    grid = "".join(f'<line x1="34" x2="634" y1="{y(v)}" y2="{y(v)}" stroke="var(--grid)"/><text x="28" y="{y(v) + 4}" text-anchor="end">{v}</text>' for v in (0, 50, 100))
    days = "".join(f'<text x="{x(now - d * 86400):.0f}" y="108" text-anchor="{a}">{n}</text>' for d, a, n in ((7, "start", "7 days ago"), (0, "end", "now")))
    dots = "".join(f'<circle cx="{x(t):.1f}" cy="{y(v):.1f}" r="8" fill="transparent"><title>{time.strftime("%a %H:%M", time.localtime(t))}: {v:.0f}% left</title></circle>' for t, v in pts)
    line = " ".join(f"{x(t):.1f},{y(v):.1f}" for t, v in pts)
    return (f'<svg viewBox="0 0 640 114" role="img" aria-label="Weekly limit left over the last 7 days, in percent">{grid}{days}'
            f'<polyline points="{line}" fill="none" stroke="var(--line)" stroke-width="2" stroke-linejoin="round"/>{dots}</svg>')

def page(models, history):
    """models = [{name, limits: [(window, percent left, reset text)], notes: [str], error}]"""
    e, cards = html.escape, ""
    for m in models:
        rows = "".join(f'<div class="row"><span>{e(w)}</span><div class="track"><div class="fill" style="width:{max(0, min(100, p)):.0f}%"></div></div>'
                       f'<b>{p:.0f}% left</b><span class="soft">{"Almost used up. " if p <= 10 else ""}Resets {e(r)}</span></div>' for w, p, r in m["limits"])
        notes = "".join(f'<p class="soft">{e(n)}</p>' for n in ([m["error"]] if m.get("error") else []) + m["notes"])
        cards += f'<section><h2>{e(m["name"])}</h2>{rows}{notes}{chart(history.get(m["name"], [])) if m["limits"] else ""}</section>'
    return (f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><meta http-equiv="refresh" content="120">'
            f'<title>Usage</title><style>{STYLE}</style><main><h1>What is left</h1><p class="soft">Updated {time.strftime("%a %d %b, %H:%M")}. '
            f'Lines show the weekly limit.</p>{cards}</main></html>')

def text(models):
    out = []
    for m in models:
        out.append(f"**{m['name']}**")
        if m["limits"]: out.append("```\n" + "\n".join(f"{w:<8}{'#' * round(p / 10):.<10} {p:3.0f}% left, resets {r}" for w, p, r in m["limits"]) + "\n```")
        out += ([m["error"]] if m.get("error") else []) + m["notes"]
    return "\n".join(out)

class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer): daemon_threads = True
def serve(path, render):
    class Page(BaseHTTPRequestHandler):
        def do_GET(self):
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
            ok = self.path == "/" and host in ("localhost", "127.0.0.1")
            body = render().encode() if ok else b"Not found"
            self.send_response(200 if ok else 404)
            for k, v in (("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"),
                         ("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'")): self.send_header(k, v)
            self.end_headers(); self.wfile.write(body)
        def address_string(self): return "local"
        def log_message(self, *a): pass
    path.unlink(missing_ok=True); s = Server(str(path), Page); os.chmod(path, 0o600); s.serve_forever()
