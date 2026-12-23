"""Encrypted storage, and renewal of Slack's expiring app tokens (xoxe.xapp-). Refresh tokens work once, so save at once."""
import base64, json, os, subprocess, time, urllib.parse, urllib.request
from pathlib import Path
STORE = Path.home() / ".config/credstore.encrypted"

class TokenError(Exception): pass

def store(name, value):
    STORE.mkdir(parents=True, exist_ok=True, mode=0o700); p = STORE / f"hub.{name}"; tmp = p.with_name("." + p.name + ".new")
    r = subprocess.run(["systemd-creds", "encrypt", "--user", f"--name=hub.{name}", "-", "-"], input=value.encode(), stdout=subprocess.PIPE, check=True)
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as f: f.write(r.stdout); f.flush(); os.fsync(f.fileno())
    tmp.replace(p)

def load(name):
    p = STORE / f"hub.{name}"
    if not p.exists(): return ""
    r = subprocess.run(["systemd-creds", "decrypt", "--user", f"--name=hub.{name}", str(p), "-"], capture_output=True)
    return r.stdout.decode().strip() if r.returncode == 0 else ""

def renew(d):
    """d = {client_id, client_secret, refresh}. Returns the updated dict, already saved."""
    basic = base64.b64encode(f"{d['client_id']}:{d['client_secret']}".encode()).decode()
    req = urllib.request.Request("https://slack.com/api/oauth.v2.access",
        urllib.parse.urlencode({"grant_type": "refresh_token", "refresh_token": d["refresh"]}).encode(), {"Authorization": "Basic " + basic})
    with urllib.request.urlopen(req, timeout=30) as r: a = json.load(r)
    if not a.get("ok"): raise TokenError(a.get("error", "unknown error"))
    new = d | {"refresh": a["refresh_token"], "access": a["access_token"], "exp": time.time() + a["expires_in"]}
    store("slack_app", json.dumps(new))                 # save before anything else can fail
    if a.get("token_type") != "app_level": raise TokenError("this refresh token belongs to a " + str(a.get("token_type")) + " token, not the app token")
    return new
