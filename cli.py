"""hub setup | login claude|chatgpt|gemini | secret gemini|muse | unlock | project NAME PATH | text WORD FILE | status | usage | dashboard | account add|use chatgpt|claude NAME
     provider add NAME URL MODEL | assign TOPIC WHO | ask WHO TEXT | route TEXT | restart | logs"""
import getpass, json, os, re, socket, subprocess, sys
from pathlib import Path
os.umask(0o077)
CONF, STORE = Path.home() / ".config/hub/config.json", Path.home() / ".config/credstore.encrypted"
def load(): return json.loads(CONF.read_text()) if CONF.exists() else {}
def save(c): CONF.parent.mkdir(parents=True, exist_ok=True); CONF.write_text(json.dumps(c, indent=1))
def restart(): subprocess.run(["systemctl", "--user", "restart", "hub"], check=True)
from slack_token import TokenError, load as saved, renew, store
def hidden(label, pat, keep=""):
    while True:
        v = getpass.getpass(label + (" (hidden, or Enter to keep the saved one): " if keep else " (hidden): ")).strip()
        if keep and not v: return keep
        if re.fullmatch(pat, v): return v
        print("That doesn't look right, try again.")
def call(op, text="", **more):
    s = socket.socket(socket.AF_UNIX); s.settimeout(1800)
    try: s.connect(f"/run/user/{os.getuid()}/hub/hub.sock")
    except OSError: sys.exit("The hub service isn't running. Try: hub restart")
    s.sendall(json.dumps({"op": op, "text": text, **more}).encode() + b"\n"); r = json.loads(s.makefile().readline())
    print(r["text"]); return 0 if r["ok"] else 1
def setup():
    from slack_sdk import WebClient
    from slack_sdk.errors import SlackApiError
    old = saved("slack_bot")
    while True:
        bot = hidden("Bot token, starts with xoxb-", r"xoxb-[\w-]+", old)
        try: me = WebClient(token=bot).auth_test(); break
        except SlackApiError as e: print(f"  Slack rejected it ({e.response['error']}). Copy it again from OAuth & Permissions."); old = ""
    store("slack_bot", bot); print("  Bot token works. Saved.")
    keep = saved("slack_app")
    while True:
        app = hidden("App token, starts with xapp- or xoxe.xapp-", r"(xoxe\.)?xapp-[\w-]+", keep)
        if app == keep and keep.startswith("{"):
            try: renew(json.loads(keep)); break
            except TokenError as e: print(f"  The saved one no longer works ({e})."); keep = ""; continue
        try: WebClient().apps_connections_open(app_token=app)
        except SlackApiError as e: print(f"  Slack rejected it ({e.response['error']}, {len(app)} characters pasted). Make a new one."); keep = ""; continue
        if app.startswith("xapp-"): store("slack_app", app); break
        print("  App token works. It expires after 12 hours, so I need three more values to renew it for you.")
        d = {"refresh": hidden("Refresh token shown next to it, starts with xoxe-", r"xoxe-[\w-]+"),
             "client_id": input("Client ID (Basic Information > App Credentials): ").strip(),
             "client_secret": hidden("Client Secret (same place, click Show)", r"\w{16,}")}
        try: renew(d); break
        except TokenError as e:
            print(f"  Slack said: {e}. " + ("Check the Client ID and Client Secret." if "client" in str(e) else "Generate a new app token and use its new refresh token."))
    print("  App token saved, and it will renew itself.")
    print("Both tokens work. Workspace:", me["team"])
    while not re.fullmatch(r"[UW][A-Z0-9]{6,}", owner := input("Your Slack member ID (Profile > ... > Copy member ID): ").strip()): print("It starts with U or W.")
    if owner == me["user_id"]: sys.exit("That is the bot's ID, not yours. Run hub setup again, your tokens are saved.")
    try: WebClient(token=bot).conversations_open(users=owner)
    except SlackApiError as e: sys.exit(f"Slack can't message that member ID ({e.response['error']}). Run hub setup again, your tokens are saved.")
    save(load() | {"owner": owner, "team": me["team_id"]}); restart()
    import time; time.sleep(4); sys.exit(call("notify", "The hub is connected. Send `help` to start."))
def unlock():
    """Unlock the login keyring over SSH. The password goes only to the local keyring service and is not stored."""
    from jeepney import DBusAddress, Properties, new_method_call
    from jeepney.io.blocking import open_dbus_connection
    root = "/org/freedesktop/secrets"; name = "org.freedesktop.secrets"
    with open_dbus_connection(bus="SESSION") as bus:
        def ask(m):
            r = bus.send_and_get_reply(m, timeout=20)
            if r.header.message_type.name == "error": raise RuntimeError(r.header.fields.get(4, "keyring error"))
            return r.body
        svc = DBusAddress(root, bus_name=name, interface="org.freedesktop.Secret.Service")
        col = ask(new_method_call(svc, "ReadAlias", "s", ("default",)))[0]
        if col == "/": sys.exit("No default keyring found.")
        locked = lambda: ask(Properties(DBusAddress(col, bus_name=name, interface="org.freedesktop.Secret.Collection")).get("Locked"))[0][1]
        if not locked(): print("Already unlocked, nothing to do."); return
        session = ask(new_method_call(svc, "OpenSession", "sv", ("plain", ("s", ""))))[1]
        pw = getpass.getpass("Keyring password, normally your login password (hidden): ").encode()
        inner = DBusAddress(root, bus_name=name, interface="org.gnome.keyring.InternalUnsupportedGuiltRiddenInterface")
        try: ask(new_method_call(inner, "UnlockWithMasterPassword", "o(oayays)", (col, (session, b"", pw, "text/plain"))))
        except RuntimeError as e: sys.exit(f"Not unlocked, probably a wrong password ({e}).")
        if locked(): sys.exit("Still locked.")
        print("Unlocked.")
a = sys.argv[1:]
match a:
    case ["setup"]: setup()
    case ["login", "claude"]: os.execlp("claude", "claude", "auth", "login")
    case ["login", "chatgpt"]: os.execlp("codex", "codex", "login", "--device-auth")
    case ["login", "gemini"]: os.execlp("agy", "agy", "login", "--no-browser")
    case ["secret", ("gemini" | "muse") as n]: store(n, hidden(n + " API key", r"\S{16,}")); restart(); print("Saved, encrypted.")
    case ["unlock"]: unlock()
    case ["account", "add", ("chatgpt" | "claude") as kind, name]:
        if not re.fullmatch(r"[a-z0-9_-]{1,20}", name) or name == "main": sys.exit("Use a short lower-case name, not main.")
        d = Path.home() / ".local/share/hub/accounts" / f"{kind}-{name}"; d.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.environ["CODEX_HOME" if kind == "chatgpt" else "CLAUDE_CONFIG_DIR"] = str(d)
        cmd = ["codex", "login", "--device-auth"] if kind == "chatgpt" else ["claude", "auth", "login"]; os.execvp(cmd[0], cmd)
    case ["account", "use", ("chatgpt" | "claude") as kind, name]:
        if name != "main" and not (Path.home() / ".local/share/hub/accounts" / f"{kind}-{name}").is_dir(): sys.exit("No such account. Add it first.")
        c = load(); c.setdefault("active", {})[kind] = name; save(c); print(f"Now using {kind} account {name}.")
    case ["provider", "add", name, url, model]:
        if not re.fullmatch(r"[a-z][a-z0-9]{1,20}", name) or name in ("claude", "sonnet", "opus", "code", "astra", "chatgpt", "codex", "gemini", "muse"): sys.exit("Use a new lower-case name.")
        if not re.match(r"https://|http://(localhost|127\.0\.0\.1)[:/]", url): sys.exit("The address must start with https:// (or http://localhost).")
        key = getpass.getpass("API key (hidden, Enter if it needs none): ").strip()
        if key: store("provider_" + name, key)
        c = load(); c.setdefault("providers", {})[name] = {"url": url, "model": model}; save(c); restart(); print(f"Added. In Slack: {name}: ...")
    case ["assign", ("claude" | "code" | "astra" | "gemini" | "muse") as t, who]:
        c = load()
        if who not in ("claude", "astra", "gemini", "muse", *c.get("providers", {})): sys.exit("Unknown model.")
        c.setdefault("assign", {})[t] = who; save(c); print(f"Messages for {t} now go to {who}.")
    case ["project", name, path]:
        p = Path(path).expanduser().resolve()
        if not re.fullmatch(r"[\w.-]+", name) or not p.is_dir() or p == Path.home() or p in Path.home().parents or p.name.startswith("."): sys.exit("Give a simple name and one project folder inside your home.")
        c = load(); c.setdefault("projects", {"workspace": str(Path.home() / "hub-workspace")})[name] = str(p); save(c); print(f"Added. In Slack: code in {name}: ...")
    case ["text", word, path]:
        p = Path(path).expanduser().resolve()
        if not re.fullmatch(r"[a-z][a-z0-9_-]{1,20}", word) or word in ("help", "usage", "status", "accounts", "projects", "stop", "about", "forget", "remember"): sys.exit("Use a new lower-case word.")
        if not p.is_file() or Path.home() not in p.parents: sys.exit("Give a text file inside your home.")
        c = load(); c.setdefault("texts", {})[word] = str(p); save(c); print(f"Added. In Slack, send: {word}")
    case ["status"]: sys.exit(call("status"))
    case ["usage"]: sys.exit(call("usage"))
    case ["dashboard"]:
        print(f"On your own computer run:\n\n  ssh -N -L 8765:/run/user/{os.getuid()}/hub/dashboard.sock YOUR-SERVER\n\nLeave it open and visit http://localhost:8765")
    case ["ask", w, *t] if t: sys.exit(call("ask", " ".join(t), who=w))
    case ["route", *t] if t: sys.exit(call("route", " ".join(t)))
    case ["restart"]: restart()
    case ["logs"]: os.execlp("journalctl", "journalctl", "--user", "-u", "hub", "-n", "80", "--no-pager")
    case _: print(__doc__)
