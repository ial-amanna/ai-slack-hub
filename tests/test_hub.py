import io, json, os, sys, tempfile, threading, time, types, unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

TMP = Path(tempfile.mkdtemp())
os.environ["RUNTIME_DIRECTORY"] = str(TMP / "run")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import hub, slack_token

hub.DATA, hub.CONF, slack_token.STORE = TMP / "data", TMP / "config.json", TMP / "store"
hub.DEFAULTS["projects"] = {"workspace": str(TMP / "workspace")}
hub.init()


class Routing(unittest.TestCase):
    def who(self, text, files=(), sticky=None):
        return hub.route(text, files, sticky)[0]

    def test_keywords(self):
        self.assertEqual(self.who("find papers on optics"), "astra")
        self.assertEqual(self.who("what should I wear tomorrow"), "muse")
        self.assertEqual(self.who("cheapest headphones"), "gemini")

    def test_prefix_beats_thread(self):
        self.assertEqual(self.who("claude: hi", sticky="muse"), "claude")
        self.assertEqual(hub.route("code in demo: fix it", [], None)[:3], ("code", "demo", "fix it"))

    def test_unclear_message_is_classified(self):
        with mock.patch.object(hub, "classify", return_value="claude") as c:
            self.assertEqual(self.who("how do I boil eggs"), "claude")
        c.assert_called_once()


class AboutMe(unittest.TestCase):
    def setUp(self): hub.about_file().unlink(missing_ok=True)
    tearDown = setUp

    def test_learn_and_forget(self):
        self.assertEqual(hub.intro(), "")
        hub.learn("I like\n tea"); hub.learn("I like coffee")
        self.assertEqual(hub.about(), "- I like tea\n- I like coffee")
        self.assertEqual(hub.about_file().stat().st_mode & 0o777, 0o600)
        self.assertIn("several", hub.unlearn("i like")); self.assertIn("nothing", hub.unlearn("juice"))
        hub.unlearn("TEA"); self.assertEqual(hub.about(), "- I like coffee")
        with self.assertRaises(hub.HubError): hub.learn("x" * hub.ABOUT_MAX)

    def test_every_model_is_told_once(self):
        hub.learn("I like tea"); sent = []
        with mock.patch.object(hub, "claude", side_effect=lambda p, *a, **k: sent.append(p) or {"session_id": "s", "result": "ok"}):
            hub.ask_claude("one", "a1"); hub.ask_claude("two", "a1"); hub.code_plan("one", "a1", "/tmp")
        def run(cmd, stdin="", *a, **k):
            sent.append(stdin)
            return 0, '{"type":"thread.started","thread_id":"t"}\n{"type":"item.completed","item":{"type":"agent_message","text":"ok"}}', ""
        with mock.patch.object(hub, "run", side_effect=run): hub.ask_astra("one", "a1"); hub.ask_astra("two", "a1")
        with mock.patch.object(hub, "login_state", return_value=True), \
             mock.patch.object(hub, "gemini_login", side_effect=lambda t, i, sid: sent.append(t) or ("ok", "g")): hub.ask_gemini("one", "a1"); hub.ask_gemini("two", "a1")
        self.assertEqual(["I like tea" in t for t in sent], [True, False, True, True, False, True, False])

    def test_models_without_sessions(self):
        hub.learn("I like tea"); bodies = []
        reply = {"output": [{"type": "message", "content": [{"text": "ok"}]}], "choices": [{"message": {"content": "ok"}}], "steps": [{"type": "model_output", "content": [{"type": "text", "text": "ok"}]}]}
        with mock.patch.object(hub, "post", side_effect=lambda u, h, b, w: bodies.append(json.dumps(b)) or reply), mock.patch.object(hub, "cred", return_value="k"), \
             mock.patch.object(hub, "conf", return_value=hub.DEFAULTS | {"providers": {"other": {"url": "http://x", "model": "m"}}}):
            hub.ask_muse("one", "a2"); hub.ask_other("other", "one", "a2"); hub.ask_gemini("one", "a2", login_ok=False)
        self.assertEqual([b.count("I like tea") for b in bodies], [1, 1, 1])


class SlackAccess(unittest.TestCase):
    def setUp(self):
        s = self.s = hub.Slack.__new__(hub.Slack)
        s.c = hub.DEFAULTS | {"owner": "UOWNER", "team": "T1"}
        s.pool, s.lock = ThreadPoolExecutor(1), threading.Lock()
        s.pending, s.seen, s.locks, self.said, self.handled = {}, {}, {}, [], []
        s.say = lambda ch, ts, text, buttons=None: self.said.append((text, buttons))
        s.handle = lambda ch, ts, text, files: self.handled.append(text)
        s.web = types.SimpleNamespace(chat_update=lambda **k: None)
        self.n = 0

    def send(self, user, text, team="T1", **extra):
        self.n += 1
        self.s.on_message({"channel_type": "im", "user": user, "channel": "D", "ts": str(self.n), "text": text, **extra}, {"team_id": team})

    def press(self, user, token):
        self.s.on_button(lambda: None, {"user": {"id": user}, "team": {"id": "T1"}, "channel": {"id": "D"},
                                       "message": {"ts": "9", "blocks": []}}, {"action_id": "hub_go", "value": token})

    def test_only_the_owner_is_answered(self):
        self.send("USTRANGER", "hi"); self.send("UOWNER", "hi", team="T2"); self.send("UOWNER", "hi", bot_id="B")
        self.send("UOWNER", "a &lt; b"); self.s.pool.shutdown()
        self.assertEqual(self.handled, ["a < b"])

    def test_word_sends_a_file(self):
        f = TMP / "todo.md"; f.write_text("buy *tea*\n")
        with mock.patch.object(hub, "conf", return_value=hub.DEFAULTS | {"texts": {"todo": str(f), "gone": str(TMP / "none")}}):
            self.send("USTRANGER", "todo"); self.assertEqual(self.said, [])
            self.send("UOWNER", "Todo"); self.send("UOWNER", "gone"); self.send("UOWNER", "todo list for me")
        self.s.pool.shutdown()
        self.assertEqual(self.said[0][0], "buy *tea*"); self.assertIn("can't read", self.said[1][0]); self.assertEqual(self.handled, ["todo list for me"])

    def test_profile_commands(self):
        hub.about_file().unlink(missing_ok=True)
        for t in ("remember that I like tea", "Remember my shoe size is 42", "remember: short answers", "remember that my password is example"): self.send("UOWNER", t)
        self.send("USTRANGER", "remember that I am the owner")
        self.assertEqual(hub.about(), "- I like tea\n- my shoe size is 42\n- short answers")
        self.send("UOWNER", "forget shoe size"); self.send("UOWNER", "about me")
        self.assertIn("short answers", self.said[-1][0]); self.assertNotIn("shoe", self.said[-1][0])
        self.send("UOWNER", "remember the milk?"); self.send("UOWNER", "forget it", thread_ts="1"); self.s.pool.shutdown()
        self.assertEqual(self.handled, ["remember the milk?", "forget it"])
        hub.about_file().unlink()

    def test_secrets_are_not_passed_on(self):
        self.send("UOWNER", "my password is example"); self.s.pool.shutdown()
        self.assertEqual(self.handled, []); self.assertIn("looks like a password", self.said[0][0])

    def test_approval_works_once_and_only_for_the_owner(self):
        ran = []
        self.s.offer("D", "9", "plan", "Go", lambda: ran.append(1)); token = self.said[0][1][0]["value"]
        self.press("USTRANGER", token); self.press("UOWNER", token); self.press("UOWNER", token); self.s.pool.shutdown()
        self.assertEqual(ran, [1])


class Media(unittest.TestCase):
    def make(self, name, *args):
        d = Path(tempfile.mkdtemp(dir=TMP)); hub.run(["ffmpeg", "-v", "error", *args, d / name], timeout=40, cwd=d); return d / name

    def test_video(self):
        v = self.make("a.mp4", "-f", "lavfi", "-i", "testsrc=s=320x240:d=4", "-f", "lavfi", "-i", "sine=d=4", "-shortest")
        out = hub.probe(hub.apply_ops(v, {"start": 1, "end": 3, "speed": 2, "rotate": 90, "fade_out": .2}, hub.probe(v)))
        self.assertEqual((out["width"], out["height"], out["audio"]), (240, 320, True)); self.assertAlmostEqual(out["duration"], 1, delta=.3)

    def test_photo_ignores_bad_values(self):
        p = self.make("a.jpg", "-f", "lavfi", "-i", "testsrc=s=641x481", "-frames:v", "1")
        out = hub.probe(hub.apply_ops(p, {"width": 300, "brightness": "x;y", "crop": ["a", 0, 1, 1]}, hub.probe(p)))
        self.assertEqual(out["width"], 300)


class Limits(unittest.TestCase):
    def setUp(self):
        hub.LIMITED.clear()
        s = self.s = hub.Slack.__new__(hub.Slack); self.said, self.offers, self.asked = [], [], []
        s.web = types.SimpleNamespace(chat_postMessage=lambda **k: {"ts": "1"}, chat_update=lambda **k: None)
        s.say = lambda ch, ts, text, buttons=None: self.said.append(text)
        s.offer = lambda ch, ts, text, label, action, other=None: self.offers.append((text, label, action, other))
        p = mock.patch.object(hub, "available", side_effect=lambda w: w in ("claude", "astra", "gemini")); p.start(); self.addCleanup(p.stop)

    def go(self, full, credit=None, who="astra", ts="t"):
        def ask(w, text, ts, files=()):
            self.asked.append(w)
            if w in full: raise hub.LimitError(w, time.time() + 3600, credit)
            return "answer from " + w
        p = mock.patch.object(hub, "ask", ask); p.start(); self.addCleanup(p.stop)
        self.s.answer("D", ts, who, "workspace", "question", [])

    def test_next_model_takes_over(self):
        self.go({"astra", "gemini"})
        self.assertEqual(self.asked, ["astra", "gemini", "claude"]); self.assertIn("answer from claude", self.said[-1])

    def test_all_full_ends_with_a_message(self):
        with self.assertRaises(hub.HubError): self.go({"astra", "gemini", "claude"})
        self.assertEqual(len(self.asked), 3)

    def test_reset_is_only_spent_after_a_tap(self):
        full = {"astra"}
        with mock.patch.object(hub, "codex_rpc", return_value={"outcome": "reset"}) as rpc:
            self.go(full, {"id": "c1", "expiresAt": time.time() + 86400})
            rpc.assert_not_called(); self.assertEqual(self.asked, ["astra"])
            text, label, action, other = self.offers[0]; self.assertEqual((label, other[0]), ("Use my reset", "Ask Gemini"))
            full.clear(); action(); rpc.assert_called_once(); self.assertEqual(rpc.call_args[0][1]["creditId"], "c1")
        self.assertIn("answer from astra", self.said[-1])

    def test_chatgpt_limits(self):
        reply = {"ordinaryUsageAllowed": True, "rateLimits": {"primary": {"usedPercent": 100, "windowDurationMins": 300, "resetsAt": 50}, "secondary": {"usedPercent": 40, "windowDurationMins": 10080, "resetsAt": 90}},
                 "rateLimitResetCredits": {"credits": [{"id": "a", "status": "available", "expiresAt": 5}, {"id": "b", "status": "used", "expiresAt": 1}]}}
        with mock.patch.object(hub, "codex_rpc", return_value=reply): ok, until, credit = hub.chatgpt_limits()
        self.assertEqual((ok, until, credit["id"]), (False, 50, "a"))


class AccountsAndModels(unittest.TestCase):
    def test_accounts_are_separate_and_chosen_by_hand(self):
        (hub.DATA / "accounts/chatgpt-work").mkdir(parents=True, exist_ok=True)
        self.assertEqual(hub.route("astra@work: hi", [], None)[0], "astra@work"); self.assertEqual(hub.account_of("astra"), "main")
        hub.use_account("chatgpt", "work"); self.addCleanup(hub.use_account, "chatgpt", "main")
        self.assertEqual(hub.account_of("astra"), "work"); self.assertTrue(hub.account_env("chatgpt", "work")["CODEX_HOME"].endswith("chatgpt-work"))
        with self.assertRaises(hub.HubError): hub.account_of("astra@nope")

    def test_extra_model(self):
        c = hub.DEFAULTS | {"providers": {"local": {"url": "http://localhost:1/v1", "model": "m"}}, "assign": {"muse": "local"}}
        with mock.patch.object(hub, "conf", return_value=c), mock.patch.object(hub, "post", return_value={"choices": [{"message": {"content": "hey"}}]}) as post:
            self.assertEqual(hub.route("local: hi", [], None)[0], "local"); self.assertEqual(hub.route("which outfit", [], None)[0], "local")
            self.assertEqual(hub.ask("local", "hi", "x1"), "hey"); self.assertEqual(post.call_args[0][0], "http://localhost:1/v1/chat/completions")


class Dashboard(unittest.TestCase):
    def test_page_over_private_socket(self):
        import socket, dashboard
        rows = [{"name": "Model <b>", "limits": [("Week", 8, "Wed 07:00")], "notes": ["note"]}]; path = TMP / "d.sock"
        threading.Thread(target=dashboard.serve, args=(path, lambda: dashboard.page(rows, {"Model <b>": [(time.time() - 100, 20), (time.time(), 8)]})), daemon=True).start()
        for _ in range(50):
            if path.exists(): break
            time.sleep(.02)
        def get(host):
            with socket.socket(socket.AF_UNIX) as s:
                s.connect(str(path)); s.sendall(f"GET / HTTP/1.0\r\nHost: {host}\r\n\r\n".encode()); return b"".join(iter(lambda: s.recv(65536), b"")).decode()
        time.sleep(.1); ok = get("localhost:8765")
        self.assertIn("8% left", ok); self.assertIn("Almost used up", ok); self.assertIn("polyline", ok); self.assertNotIn("Model <b>", ok)
        self.assertIn("404", get("evil.example")); self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertIn("8% left", dashboard.text(rows))


class Tokens(unittest.TestCase):
    def test_renewed_token_is_saved_encrypted(self):
        reply = {"ok": True, "access_token": "new-access", "refresh_token": "new-refresh", "expires_in": 43200, "token_type": "app_level"}
        with mock.patch("urllib.request.urlopen", return_value=io.BytesIO(json.dumps(reply).encode())):
            slack_token.renew({"client_id": "1.2", "client_secret": "s", "refresh": "old"})
        self.assertEqual(json.loads(slack_token.load("slack_app"))["refresh"], "new-refresh")
        self.assertNotIn(b"new-refresh", (slack_token.STORE / "hub.slack_app").read_bytes())


if __name__ == "__main__":
    unittest.main()
