"""The setup page, tested over real local requests. Google and the key store are replaced."""
import http.client
import io
import json
import os
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/watch-video/scripts"))
import setup_page  # noqa: E402
import watch  # noqa: E402

KEY = "test-key-0123456789abcdef"


class PageTest(unittest.TestCase):
    def setUp(self):
        self.google = mock.patch.object(watch, "request", return_value=({}, b"{}")).start()
        self.store = mock.patch.object(watch, "save_key", return_value="the test store").start()
        self.files = mock.patch.object(watch, "save_files_choice").start()
        self.addCleanup(mock.patch.stopall)
        self.server = setup_page.Page()
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def send(self, method="POST", path=None, body=None, **headers):
        head = {"Origin": self.server.origin, "Content-Type": "application/json", **headers}
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        c.request(method, path or self.server.path, body if body is not None else json.dumps({"key": KEY}),
                  {k: v for k, v in head.items() if v is not None})
        r = c.getresponse()
        text = r.read().decode()
        c.close()
        return r, text

    def test_good_key_is_saved_and_ends_setup(self):
        r, text = self.send()
        self.assertEqual((r.status, json.loads(text)["ok"]), (200, True))
        self.store.assert_called_once_with(KEY)
        self.assertTrue(self.server.finished.wait(2))
        self.assertNotIn(KEY, text)

    def test_choice_about_files_is_saved_only_with_a_good_key(self):
        for ticked, saved in ((True, "gemini"), (False, "local")):
            self.send(body=json.dumps({"key": KEY, "files": ticked}))
            self.files.assert_called_with(saved)
        self.files.reset_mock()
        self.send(body=json.dumps({"key": "short", "files": True}))
        self.assertEqual(self.send(body=json.dumps({"key": KEY, "files": "yes"}))[0].status, 400)
        self.files.assert_not_called()

    def test_box_shows_the_saved_choice(self):
        for choice, ticked in (("gemini", True), ("local", False), (None, False)):
            with mock.patch.object(watch, "files_choice", return_value=choice):
                text = self.send("GET", body="")[1]
            self.assertEqual('id="files" checked>' in text, ticked)
            self.assertNotIn("FILES_TICKED", text)

    def test_rejected_key_is_not_saved(self):
        self.google.side_effect = watch.GeminiError("key", "API key not valid")
        r, text = self.send()
        self.assertFalse(json.loads(text)["ok"])
        self.store.assert_not_called()
        self.assertFalse(self.server.finished.is_set())

    def test_nonsense_never_reaches_google_or_the_store(self):
        for bad in ("short", 'x" -s other -w stolen-key-value', "a" * 300, "key\nadd-generic-password aaaaaa"):
            _, text = self.send(body=json.dumps({"key": bad}))
            self.assertFalse(json.loads(text)["ok"], bad)
        for body in ("not json", "[]", '{"key": 5}', "x" * 5000):
            self.assertEqual(self.send(body=body)[0].status, 400)
        self.google.assert_not_called()
        self.store.assert_not_called()

    def test_other_sites_cannot_submit(self):
        for headers in ({"Origin": "https://evil.test"}, {"Origin": None}, {"Host": "evil.test"}):
            self.assertEqual(self.send(**headers)[0].status, 404, headers)
        self.assertEqual(self.send(path="/guess")[0].status, 404)
        self.store.assert_not_called()

    def test_page_is_locked_down(self):
        r, text = self.send("GET", body="")
        self.assertEqual(r.status, 200)
        self.assertIn("https://aistudio.google.com/apikey", text)
        self.assertNotIn("NONCE", text)
        self.assertIn("default-src 'none'", r.headers["Content-Security-Policy"])
        self.assertEqual(r.headers["Referrer-Policy"], "no-referrer")
        self.assertEqual(self.send("GET", path="/", body="")[0].status, 404)
        self.assertEqual(self.server.server_address[0], "127.0.0.1")


class FirstRun(unittest.TestCase):
    def go(self, key=None, **env):
        clean = {k: v for k, v in os.environ.items()
                 if k not in ("CI", "SSH_CONNECTION", "CLAUDE_CODE_ENTRYPOINT")}
        with mock.patch.dict("os.environ", {**clean, "CLAUDE_PLUGIN_DATA": self.dir, **env}, clear=True), \
                mock.patch.object(watch, "get_key", return_value=key), \
                mock.patch("subprocess.Popen") as opened, redirect_stdout(io.StringIO()) as out:
            self.assertEqual(setup_page.first_run(), 0)
        return opened.call_count, out.getvalue()

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = d.name + "/data"

    def test_opens_once(self):
        count, out = self.go()
        self.assertEqual(count, 1)
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["hookEventName"], "SessionStart")
        self.assertEqual(self.go(), (0, ""))

    def test_stays_quiet_when_a_key_exists(self):
        self.assertEqual(self.go(key=KEY), (0, ""))

    def test_stays_quiet_in_automation_but_still_opens_later(self):
        for env in ({"CI": "1"}, {"SSH_CONNECTION": "x"}, {"CLAUDE_CODE_ENTRYPOINT": "sdk-cli"}):
            self.assertEqual(self.go(**env), (0, ""), env)
        self.assertEqual(self.go(CLAUDE_CODE_ENTRYPOINT="claude-desktop")[0], 1)


if __name__ == "__main__":
    unittest.main()
