"""Run with: python3 -m unittest discover tests   (no network, no key, no video needed)"""
import argparse
import io
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/watch-video/scripts"))
import watch  # noqa: E402

KEY = "test-key-0123456789abcdef"
YT = "https://www.youtube.com/watch?v=abc"


def options(source, **kw):
    base = dict(source=source, ask=None, fast=False, start=None, end=None, lang=None, out=None,
                allow_upload=False, local=False, transcript=False)
    return argparse.Namespace(**{**base, **kw})


class Routing(unittest.TestCase):
    """Who gets to see the video."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.file = Path(self.dir.name) / "client.mp4"
        self.file.write_bytes(b"private bytes")
        self.addCleanup(self.dir.cleanup)
        self.net = self.patch("request")
        self.ask = self.patch("ask_gemini", return_value=("report", 10))
        self.local = self.patch("watch_locally", side_effect=lambda p, a, why, tried: f"LOCAL {why} {tried}")
        self.down = self.patch("download", side_effect=lambda url, folder: self.file)
        self.patch("probe", return_value={"duration": 10.0, "video": True, "audio": True})
        self.length = self.patch("link_length", return_value=60.0)
        self.choice = self.patch("files_choice", return_value=None)
        self.flashes = self.patch("brief_changes", return_value="")
        self.key = self.patch("get_key", return_value=KEY)
        nap = mock.patch("watch.time.sleep")
        self.addCleanup(nap.stop)
        nap.start()

    def patch(self, name, **kw):
        p = mock.patch.object(watch, name, **kw)
        self.addCleanup(p.stop)
        return p.start()

    def assert_nothing_sent(self):
        self.net.assert_not_called()
        self.ask.assert_not_called()

    def test_file_stays_local(self):
        self.assertIn("LOCAL", watch.analyze(options(str(self.file))))
        self.assert_nothing_sent()

    def test_file_stays_local_with_fast(self):
        self.assertIn("LOCAL", watch.analyze(options(str(self.file), fast=True)))
        self.assert_nothing_sent()

    def test_files_follow_the_saved_choice(self):
        self.choice.return_value = "local"
        self.assertIn("you chose to keep", watch.analyze(options(str(self.file))))
        self.assert_nothing_sent()
        self.choice.return_value = "gemini"
        self.flashes.return_value = "\nFLASH 0:17.2"
        out = watch.analyze(options(str(self.file)))
        self.assertIn("ROUTE: gemini-3.5-flash ", out)
        self.assertIn("FLASH 0:17.2", out)

    def test_local_flag_beats_the_saved_choice(self):
        self.choice.return_value = "gemini"
        self.assertIn("LOCAL", watch.analyze(options(str(self.file), local=True)))
        self.assert_nothing_sent()

    def test_short_files_skip_the_lighter_model(self):
        self.choice.return_value = "gemini"
        self.ask.side_effect = watch.GeminiError("quota", "429")
        self.assertIn("LOCAL the free Gemini limit", watch.analyze(options(str(self.file))))
        self.assertEqual([c[0][0] for c in self.ask.call_args_list], ["gemini-3.5-flash"])

    def test_share_links_stay_local(self):
        self.choice.return_value = "gemini"  # the choice is about files, not other people's links
        for url in ("https://drive.google.com/file/d/1", "https://vimeo.com/123", "https://f.io/x",
                    "https://notyoutube.com/a", "https://youtube.com.evil.test/a",
                    "https://evil.test/?u=youtube.com"):
            self.assertIn("LOCAL", watch.analyze(options(url)), url)
        self.assert_nothing_sent()

    def test_local_flag_beats_public_link(self):
        self.assertIn("LOCAL", watch.analyze(options(YT, local=True)))
        self.assert_nothing_sent()

    def test_youtube_goes_by_link(self):
        self.assertIn("ROUTE: gemini-3.5-flash ", watch.analyze(options(YT)))
        self.assertEqual(self.ask.call_args[0][1]["uri"], YT)
        self.down.assert_not_called()

    def test_public_post_is_downloaded_then_sent(self):
        watch.analyze(options("https://www.instagram.com/reel/x/"))
        self.assertIn("data", self.ask.call_args[0][1])

    def test_allowed_file_is_sent(self):
        watch.analyze(options(str(self.file), allow_upload=True))
        self.ask.assert_called_once()

    def test_no_key_goes_local(self):
        self.key.return_value = None
        self.assertIn("no Gemini key", watch.analyze(options(YT)))
        self.assert_nothing_sent()

    def test_busy_uses_second_model(self):
        self.ask.side_effect = [watch.GeminiError("busy", "503")] * 2 + [("report", 5)]
        out = watch.analyze(options(YT))
        self.assertIn("ROUTE: gemini-3.5-flash-lite", out)
        self.assertIn("SKIPPED: gemini-3.5-flash: busy", out)

    def test_briefly_busy_model_gets_a_second_chance(self):
        self.ask.side_effect = [watch.GeminiError("busy", "503"), ("report", 5)]
        self.assertIn("ROUTE: gemini-3.5-flash ", watch.analyze(options(YT)))

    def test_first_cause_survives_a_failed_download(self):
        self.ask.side_effect = watch.GeminiError("key", "API key not valid")
        self.down.side_effect = watch.Problem("403")
        with self.assertRaisesRegex(watch.Problem, "rejected the API key.*403"):
            watch.analyze(options(YT))

    def test_all_models_failing_goes_local_without_upload(self):
        self.ask.side_effect = watch.GeminiError("quota", "429")
        out = watch.analyze(options(YT))
        self.assertIn("LOCAL the free Gemini limit was reached", out)
        self.assertEqual(self.ask.call_count, 2)
        self.net.assert_not_called()

    def test_bad_key_does_not_try_every_model(self):
        self.ask.side_effect = watch.GeminiError("key", "API key not valid")
        self.assertIn("setup", watch.analyze(options(YT)))
        self.assertEqual(self.ask.call_count, 1)

    def test_fast_pass_failure_is_reported(self):
        def answer(model, part, prompt, key, timeout):
            if prompt == watch.FAST_PROMPT:
                raise watch.GeminiError("busy", "503")
            return "report", 5
        self.ask.side_effect = answer
        out = watch.analyze(options(YT, fast=True))
        self.assertIn("report", out)
        self.assertIn("FAST PASS FAILED", out)

    def test_long_links_use_the_quick_model_and_fewer_frames(self):
        self.length.return_value = 3600.0
        self.assertIn("ROUTE: gemini-3.5-flash-lite", watch.analyze(options(YT)))
        self.assertEqual(self.ask.call_args[0][1]["processing"]["fps"], 0.33)

    def test_long_videos_are_summed_up_unless_a_transcript_is_asked_for(self):
        self.length.return_value = 900.0
        watch.analyze(options(YT))
        self.assertIn("Do not transcribe", self.ask.call_args[0][2])
        watch.analyze(options(YT, transcript=True))
        self.assertIn("word for word", self.ask.call_args[0][2])

    def test_times_past_the_end_are_flagged(self):
        self.length.return_value = 3588.0
        self.ask.side_effect = None
        self.ask.return_value = ("Security 45:44, poisoning 62:21, end 59:48, also 1:02:21", 5)
        out = watch.analyze(options(YT))
        self.assertIn("(62:21, 1:02:21)", out)
        self.ask.return_value = ("Security 45:44, a 16:9 picture, 00:14.8", 5)
        self.assertNotIn("WARNING", watch.analyze(options(YT)))

    def test_clocks_shown_on_screen_are_not_flagged(self):
        for shown in ("* `0:00 / 0:35`", "player at 0:00 / 0:35", 'reads "Ends at 0:35 sharp"'):
            self.assertEqual(watch.impossible_times(shown, 20.0), [], shown)
        self.assertEqual(watch.impossible_times("**0:35** and `0:41`", 20.0), ["0:35", "0:41"])

    def test_long_links_do_not_fall_back_to_this_computer(self):
        self.length.return_value = 3600.0
        self.ask.side_effect = watch.GeminiError("quota", "429")
        with self.assertRaisesRegex(watch.Problem, "1:00:00 long"):
            watch.analyze(options(YT))
        self.down.assert_not_called()

    def test_a_short_part_of_a_long_link_is_treated_as_short(self):
        self.length.return_value = 3600.0
        watch.analyze(options(YT, start=3000.0, end=3060.0))
        self.assertNotIn("fps", self.ask.call_args[0][1]["processing"])

    def test_other_schemes_are_refused(self):
        for bad in ("file:///etc/passwd", "ftp://x/y", "javascript://x"):
            with self.assertRaises(watch.Problem):
                watch.analyze(options(bad))


class Requests(unittest.TestCase):
    def test_key_is_removed_from_errors(self):
        body = io.BytesIO(f'{{"error":{{"message":"bad API key {KEY}"}}}}'.encode())
        err = urllib.error.HTTPError("https://x", 400, "Bad", {}, body)
        with mock.patch("urllib.request.urlopen", side_effect=err):
            with self.assertRaises(watch.GeminiError) as c:
                watch.request("GET", "https://x", KEY)
        self.assertNotIn(KEY, str(c.exception))
        self.assertEqual(c.exception.kind, "key")

    def test_error_kinds(self):
        for code, text, kind in ((503, "", "busy"), (429, "", "quota"), (404, "", "model"),
                                 (403, "Permission denied", "key"), (400, "Unsupported video", "video"),
                                 (403, "The YouTube video is private", "video")):
            self.assertEqual(watch.error_kind(code, text), kind, (code, text))

    def test_google_is_asked_not_to_store(self):
        with mock.patch.object(watch, "request", return_value=({}, b'{"steps":[{"content":[{"type":"text","text":"hi"}]}]}')) as r:
            self.assertEqual(watch.ask_gemini("m", {}, "p", KEY, 5)[0], "hi")
        self.assertIs(r.call_args[0][3]["store"], False)

    def test_upload_address_must_be_google(self):
        with tempfile.NamedTemporaryFile(suffix=".mp4") as f, \
                mock.patch.object(watch, "request", return_value=({"x-goog-upload-url": "https://evil.test/u"}, b"")) as r:
            with self.assertRaises(watch.GeminiError):
                watch.upload(Path(f.name), "video/mp4", KEY)
        self.assertEqual(r.call_count, 1)

    def test_setup_needs_a_terminal(self):
        with mock.patch("sys.stdin", io.StringIO(KEY)), mock.patch.object(watch, "save_key") as s, \
                mock.patch("sys.stderr", io.StringIO()):
            self.assertEqual(watch.setup(terminal=True), 2)
        s.assert_not_called()


class Picture(unittest.TestCase):
    N = watch.GRID_W * watch.GRID_H

    def flat(self, *rgb):
        return bytes(rgb) * self.N

    def test_flash_of_equal_brightness_is_found(self):
        green, red = self.flat(20, 110, 60), self.flat(230, 20, 20)
        changes, brief = watch.find_changes([green] * 20 + [red] * 5 + [green] * 20, 12)
        self.assertEqual([c[0] for c in changes], [20, 25])
        self.assertEqual(brief, [(20, 25)])

    def test_steady_movement_is_not_a_change(self):
        frames = []
        for k in range(24):
            f = bytearray(self.flat(0, 0, 0))
            for y in range(6, 12):
                i = (y * watch.GRID_W + k) * 3
                f[i:i + 18] = b"\xff" * 18
            frames.append(bytes(f))
        self.assertEqual(watch.find_changes(frames, 12)[0], [])

    def test_changes_are_always_among_the_frames(self):
        picked = watch.pick_frames(12 * 600, 12, [(3333, 0.9), (17, 0.5)], False)
        self.assertTrue({3333, 17} <= set(picked))
        self.assertLessEqual(len(picked), 45 + 27 + 1)


class Sound(unittest.TestCase):
    def test_lines_over_silence_are_dropped(self):
        kept, dropped = watch.check_speech([(19, 24, "real"), (30, 35, "invented")], [(20, 24.3), (36, 42)])
        self.assertEqual(kept, [(20, 24, "real")])
        self.assertEqual([d[2] for d in dropped], ["invented"])

    def test_sounds_outside_speech_are_listed(self):
        found = watch.other_sounds([(2, 5.8), (20, 24.3), (27.5, 28.2), (36, 42)], [(2, 5.8, "a"), (20, 23, "b")])
        self.assertEqual(found, [(27.5, 28.2), (36, 42)])

    def test_whisper_notes_are_not_speech(self):
        srt = "1\n00:00:01,000 --> 00:00:02,500\n[Music]\n\n2\n00:01:01,000 --> 00:01:02,500\nHello\nthere\n"
        self.assertEqual(watch.parse_srt(srt), [(61.0, 62.5, "Hello there")])


class Times(unittest.TestCase):
    def test_reading_and_writing(self):
        for text, value in (("75", 75), ("1:15", 75), ("1:02:03", 3723), ("0:01.5", 1.5)):
            self.assertEqual(watch.parse_time(text), value)
        for bad in ("abc", "1:2:3:4", "-5", ""):
            with self.assertRaises(argparse.ArgumentTypeError):
                watch.parse_time(bad)
        self.assertEqual(watch.clock(59.97), "1:00.0")
        self.assertEqual(watch.clock(3723.4), "1:02:03.4")


if __name__ == "__main__":
    unittest.main()
