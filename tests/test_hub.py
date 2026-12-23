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


class Tokens(unittest.TestCase):
    def test_renewed_token_is_saved_encrypted(self):
        reply = {"ok": True, "access_token": "new-access", "refresh_token": "new-refresh", "expires_in": 43200, "token_type": "app_level"}
        with mock.patch("urllib.request.urlopen", return_value=io.BytesIO(json.dumps(reply).encode())):
            slack_token.renew({"client_id": "1.2", "client_secret": "s", "refresh": "old"})
        self.assertEqual(json.loads(slack_token.load("slack_app"))["refresh"], "new-refresh")
        self.assertNotIn(b"new-refresh", (slack_token.STORE / "hub.slack_app").read_bytes())


if __name__ == "__main__":
    unittest.main()
