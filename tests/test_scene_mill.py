"""Characterisation tests for wn-scene-mill.py: lock folder -> system prompt, scene listing,
settings JSON, provider inference, chat request building (urlopen mocked) and the batch queue
logic (MillApp._run_queue called unbound on a stub, so no Tk window is created).

No real network, no real API key: every key below is a dummy string.
"""
import io
import json
import threading
import unittest
from unittest import mock
from urllib.error import HTTPError, URLError

from helpers import TempDirCase, mill_mod

m = mill_mod()


class FakeResp:
    def __init__(self, payload):
        self._b = json.dumps(payload).encode("utf-8")

    def read(self):
        return self._b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def ok_payload(text="Hello."):
    return {"choices": [{"message": {"content": text}}]}


class BuildSystem(TempDirCase):
    def test_fallback_when_no_lock_dir_or_empty_dir(self):
        self.assertEqual(m.build_system(None), m.FALLBACK_SYSTEM)
        (self.tmp / "lock").mkdir()
        self.assertEqual(m.build_system(self.tmp / "lock"), m.FALLBACK_SYSTEM)

    def test_joins_prompt_glossary_voices_in_fixed_order(self):
        lock = self.tmp / "lock"
        self.write("lock/voices.txt", "V body\n\n")
        self.write("lock/prompt.txt", "  P body  ")
        self.write("lock/glossary.txt", "魔王 = Demon King\n")
        self.write("lock/other.txt", "ignored")
        self.assertEqual(
            m.build_system(lock),
            "## prompt.txt\nP body\n\n## glossary.txt\n魔王 = Demon King\n\n## voices.txt\nV body",
        )

    def test_missing_files_are_skipped_and_cp932_is_read(self):
        lock = self.tmp / "lock"
        self.write("lock/glossary.txt", "用語 = term".encode("cp932"))
        self.assertEqual(m.build_system(lock), "## glossary.txt\n用語 = term")

    def test_lock_dir_is_only_read(self):
        lock = self.tmp / "lock"
        self.write("lock/prompt.txt", "P")
        before = (lock / "prompt.txt").read_bytes()
        m.build_system(lock)
        self.assertEqual((lock / "prompt.txt").read_bytes(), before)
        self.assertEqual(sorted(p.name for p in lock.iterdir()), ["prompt.txt"])


class SceneFiles(TempDirCase):
    def test_filtering_and_natural_order(self):
        for n in ["scene10.txt", "scene2.txt", "scene1.TXT", "raw.txt", "RAW_FULL.txt", "raw_full.en.txt",
                  "a_break.txt", "003_front.txt", "p-caution.txt", "001_p-12.txt", "x_p-1.txt",
                  "notes.md", "scene3.en.txt"]:
            self.write("in/" + n, "x")
        (self.tmp / "in" / "subdir.txt").mkdir()
        names = [p.name for p in m.scene_files(self.tmp / "in")]
        # '_front'/'_break' anywhere and p-N markers are skipped; .en.txt outputs are NOT skipped.
        # 'x_p-1' is not skipped: \b does not fire after '_' and the '_\d*_p-N' form needs two underscores.
        self.assertEqual(names, ["scene1.TXT", "scene2.txt", "scene3.en.txt", "scene10.txt", "x_p-1.txt"])

    def test_out_path(self):
        self.assertEqual(m.out_path_for(self.tmp / "in" / "001_a.txt", self.tmp / "out"),
                         self.tmp / "out" / "001_a.en.txt")


class SettingsAndProviders(TempDirCase):
    def test_paths_live_under_the_isolated_config_dir(self):
        self.assertEqual(m.mill_settings_path(), self.config_dir / "mill.json")
        self.assertEqual(m.queue_store_path(), self.config_dir / "queues.json")

    def test_load_missing_or_corrupt_or_non_dict(self):
        self.assertEqual(m.load_mill_settings(), {})
        self.config_dir.mkdir(parents=True)
        m.mill_settings_path().write_text("{not json", encoding="utf-8")
        self.assertEqual(m.load_mill_settings(), {})
        m.mill_settings_path().write_text("[1,2]", encoding="utf-8")
        self.assertEqual(m.load_mill_settings(), {})

    def test_load_validates_each_field(self):
        self.config_dir.mkdir(parents=True)
        m.mill_settings_path().write_text(json.dumps({
            "api": " http://x/v1 ", "key": "dummy-key", "model": "", "provider": "Nope",
            "temp": "0.3", "pause": 4, "timeout": "90", "ctx": "abc", "overwrite": "yes",
        }), encoding="utf-8")
        self.assertEqual(m.load_mill_settings(), {
            "api": "http://x/v1", "key": "dummy-key", "temp": "0.3", "pause": "4", "timeout": "90",
        })

    def test_load_keeps_known_provider_and_bool_overwrite_and_int_ctx(self):
        self.config_dir.mkdir(parents=True)
        m.mill_settings_path().write_text(json.dumps(
            {"provider": "OpenAI", "ctx": 8192.9, "overwrite": False}), encoding="utf-8")
        self.assertEqual(m.load_mill_settings(), {"provider": "OpenAI", "ctx": "8192", "overwrite": False})

    def test_save_roundtrip_creates_dir_and_keeps_unicode(self):
        m.save_mill_settings({"model": "モデル", "api": "http://127.0.0.1:1234/v1"})
        text = m.mill_settings_path().read_text(encoding="utf-8")
        self.assertIn("モデル", text)
        self.assertEqual(m.load_mill_settings(), {"model": "モデル", "api": "http://127.0.0.1:1234/v1"})

    def test_save_swallows_errors(self):
        with mock.patch.object(m, "write_json", side_effect=OSError("disk")):
            m.save_mill_settings({"a": 1})  # must not raise

    def test_infer_provider(self):
        self.assertEqual(m.infer_provider("https://api.openai.com/v1/"), "OpenAI")
        self.assertEqual(m.infer_provider("https://openrouter.ai/api/v1"), "OpenRouter")
        self.assertEqual(m.infer_provider("http://127.0.0.1:1234/v1"), "LM Studio")
        self.assertEqual(m.infer_provider("http://example.test/v1"), "Custom")
        self.assertEqual(m.infer_provider("", None), "Custom")
        self.assertEqual(m.infer_provider("https://api.openai.com/v1", "xAI Grok"), "xAI Grok")  # saved wins
        self.assertEqual(m.infer_provider("https://api.openai.com/v1", "Bogus"), "OpenAI")

    def test_is_local_api(self):
        for url in ("http://127.0.0.1:1234/v1", "http://localhost/v1", "http://[::1]:8080/v1", "HTTP://LOCALHOST/v1"):
            self.assertTrue(m.is_local_api(url), url)
        for url in ("https://api.openai.com/v1", "http://192.168.1.5:1234/v1", "", "not a url"):
            self.assertFalse(m.is_local_api(url), url)

    def test_provider_table(self):
        self.assertEqual(m.PROVIDER_NAMES, ("LM Studio", "Ollama", "OpenAI", "OpenRouter", "xAI Grok", "Custom"))
        self.assertEqual(m.PROVIDERS["Ollama"]["api"], "http://127.0.0.1:11434/v1")
        self.assertIsNone(m.PROVIDERS["Custom"]["api"])
        self.assertEqual(m.PROVIDERS["xAI Grok"]["api"], "https://api.x.ai/v1")
        self.assertNotIn(None, m.SAMPLE_MODELS)


class PostChat(unittest.TestCase):
    def call(self, resp=None, exc=None, **kw):
        args = dict(api_base="http://h:1/v1/", api_key="dummy-key", model="mdl", system="SYS",
                    user="USR", temperature=0.3, timeout=12)
        args.update(kw)
        with mock.patch.object(m, "urlopen", side_effect=exc, return_value=resp) as uo:
            try:
                out = m.post_chat(**args)
            finally:
                self.uo = uo
        return out

    def test_request_shape(self):
        out = self.call(FakeResp(ok_payload("Hi")))
        self.assertEqual(out, "Hi")
        req = self.uo.call_args.args[0]
        self.assertEqual(self.uo.call_args.kwargs, {"timeout": 12})
        self.assertEqual(req.full_url, "http://h:1/v1/chat/completions")
        self.assertEqual(req.get_method(), "POST")
        self.assertEqual(req.get_header("Content-type"), "application/json")
        self.assertEqual(req.get_header("Authorization"), "Bearer dummy-key")
        body = json.loads(req.data.decode("utf-8"))
        self.assertEqual(body, {
            "model": "mdl", "temperature": 0.3,
            "messages": [{"role": "system", "content": "SYS"}, {"role": "user", "content": "USR"}],
        })

    def test_max_tokens_only_when_positive(self):
        self.call(FakeResp(ok_payload()), max_tokens=300.0)
        self.assertEqual(json.loads(self.uo.call_args.args[0].data)["max_tokens"], 300)
        for v in (None, 0, -5):
            self.call(FakeResp(ok_payload()), max_tokens=v)
            self.assertNotIn("max_tokens", json.loads(self.uo.call_args.args[0].data))

    def test_japanese_is_sent_as_raw_utf8_not_escaped(self):
        self.call(FakeResp(ok_payload()), user="魔王")
        # json.dumps default ensure_ascii=True: non-ASCII is \u-escaped on the wire
        self.assertIn(b"\\u9b54\\u738b", self.uo.call_args.args[0].data)

    def test_http_error_is_wrapped_and_body_truncated(self):
        err = HTTPError("http://x", 429, "Too Many", {}, io.BytesIO(b"E" * 2000))
        with self.assertRaises(RuntimeError) as cm:
            self.call(exc=err)
        msg = str(cm.exception)
        self.assertTrue(msg.startswith("HTTP 429: "))
        self.assertEqual(len(msg), len("HTTP 429: ") + 800)

    def test_url_error(self):
        with self.assertRaises(RuntimeError) as cm:
            self.call(exc=URLError("refused"))
        self.assertIn("Cannot reach API at http://h:1/v1/chat/completions", str(cm.exception))

    def test_payload_error_and_empty_choices(self):
        with self.assertRaises(RuntimeError) as cm:
            self.call(FakeResp({"error": {"message": "bad"}}))
        self.assertIn("bad", str(cm.exception))
        with self.assertRaises(RuntimeError) as cm:
            self.call(FakeResp({"choices": []}))
        self.assertEqual(str(cm.exception), "Empty choices from API")

    def test_null_content_gives_empty_string(self):
        self.assertEqual(self.call(FakeResp({"choices": [{"message": {"content": None}}]})), "")
        self.assertEqual(self.call(FakeResp({"choices": [{}]})), "")


class EmptyLockFile(TempDirCase):
    def test_zero_byte_lock_file_is_treated_as_absent(self):
        self.write("lock/prompt.txt", "P")
        self.write("lock/glossary.txt", b"")
        self.assertEqual(m.build_system(self.tmp / "lock"), "## prompt.txt\nP")

    def test_whitespace_only_lock_file_is_treated_as_absent(self):
        self.write("lock/glossary.txt", " \n")
        self.assertEqual(m.build_system(self.tmp / "lock"), m.FALLBACK_SYSTEM)


class OcrTags(unittest.TestCase):
    def test_strip_ocr_tags(self):
        self.assertEqual(m.strip_ocr_tags("[p001]\n本文\n  [P-12]　\n[p_3]\nx [p4] y\n[img_1]\n"),
                         "\n本文\n\n\nx [p4] y\n[img_1]\n")


class StubApp:
    """Just enough of MillApp for _run_queue; collects log lines and pauses."""

    def __init__(self):
        self.stop_event = threading.Event()
        self.logs = []
        self.pauses = []

    def _log(self, msg):
        self.logs.append(msg)

    def _ui(self, fn):
        pass

    def _refresh_scenes(self):
        pass

    def _pause(self, seconds):
        self.pauses.append(seconds)
        # mirror the real _pause: honour stop requests, but never actually sleep

    def run(self, files, out_dir, lock_dir=None, **kw):
        args = dict(api="http://h/v1", key="dummy-key", model="mdl", temp=0.3, timeout=5,
                    overwrite=False, pause=4.0, ctx=8192)
        args.update(kw)
        m.MillApp._run_queue(self, files, out_dir, lock_dir, args.pop("api"), args.pop("key"),
                             args.pop("model"), args.pop("temp"), args.pop("timeout"),
                             args.pop("overwrite"), args.pop("pause"), args.pop("ctx"))


JP = "これは日本語の長い文章です。" * 10  # > MIN_SCENE_CHARS (140 chars)


class RunQueue(TempDirCase):
    def setUp(self):
        super().setUp()
        self.out = self.tmp / "out"
        self.out.mkdir()
        self.app = StubApp()

    def src(self, name="001_a.txt", text=JP):
        return self.write("in/" + name, text)

    def run_q(self, files, replies, **kw):
        with mock.patch.object(m, "post_chat", side_effect=replies) as pc:
            self.app.run(files, self.out, **kw)
        self.pc = pc
        return pc

    def last_log(self):
        return self.app.logs[-1]

    def test_happy_path_writes_en_file_and_strips_trailing_rules(self):
        s = self.src()
        self.run_q([s], ["Line one.\r\nLine two.  ⸻\n──\n"])
        self.assertEqual((self.out / "001_a.en.txt").read_text(encoding="utf-8"), "Line one.\nLine two.\n")
        self.assertTrue(self.last_log().endswith("Done. ok=1 skip=0 fail=0"))
        self.assertEqual(self.app.pauses, [4.0])

    def test_user_message_is_fenced_and_page_numbers_stripped(self):
        s = self.src(text="[0017]\n" + JP + "\n[p001]")
        self.run_q([s], ["ok"])
        args = self.pc.call_args.args
        api, key, model, system, user, temp, timeout, max_tok = args
        self.assertEqual((api, key, model, temp, timeout), ("http://h/v1", "dummy-key", "mdl", 0.3, 5))
        self.assertEqual(system, m.FALLBACK_SYSTEM)
        self.assertTrue(user.startswith(m.USER_PREFIX) and user.endswith(m.USER_SUFFIX))
        self.assertNotIn("[0017]", user)
        self.assertNotIn("[p001]", user)   # OCR page tags are stripped before sending
        self.assertIn(JP, user)

    def test_max_tokens_estimate(self):
        s = self.src()
        self.run_q([s], ["ok"], ctx=8192)
        user = m.USER_PREFIX + JP + m.USER_SUFFIX
        wide = sum(1 for ch in user if ord(ch) >= 0x2E80)
        est = max(1, round(wide * 1.1 + (len(user) - wide) * 0.3 + len(m.FALLBACK_SYSTEM) * 0.3))
        self.assertEqual(self.pc.call_args.args[-1], max(128, 8192 - est))
        self.pc.reset_mock()
        self.run_q([self.src("002_b.txt")], ["ok"], ctx=100)
        self.assertEqual(self.pc.call_args.args[-1], 128)  # floor

    def test_lock_dir_goes_into_system_prompt(self):
        lock = self.tmp / "lock"
        self.write("lock/prompt.txt", "RULES")
        self.run_q([self.src()], ["ok"], lock_dir=lock)
        self.assertEqual(self.pc.call_args.args[3], "## prompt.txt\nRULES")

    def test_skips_existing_unless_overwrite(self):
        s = self.src()
        (self.out / "001_a.en.txt").write_text("OLD\n", encoding="utf-8")
        self.run_q([s], [])
        self.pc.assert_not_called()
        self.assertEqual((self.out / "001_a.en.txt").read_text(encoding="utf-8"), "OLD\n")
        self.assertTrue(self.last_log().endswith("ok=0 skip=1 fail=0"))
        self.run_q([s], ["NEW"], overwrite=True)
        self.assertEqual((self.out / "001_a.en.txt").read_text(encoding="utf-8"), "NEW\n")

    def test_skips_empty_stub_and_unreadable(self):
        a = self.src("a.txt", "  \n")
        b = self.src("b.txt", "短い")
        c = self.write("in/c.txt", b"")          # empty file -> read_text ValueError
        self.run_q([a, b, c], [])
        self.pc.assert_not_called()
        joined = "\n".join(self.app.logs)
        self.assertIn("SKIP a.txt (empty)", joined)
        self.assertIn("SKIP b.txt (2 chars, stub)", joined)
        self.assertIn("SKIP c.txt (unreadable", joined)
        self.assertTrue(self.last_log().endswith("ok=0 skip=3 fail=0"))

    def test_context_overflow_retries_once_with_256_tokens(self):
        s = self.src()
        self.run_q([s], [RuntimeError("HTTP 400: input exceeds the context length"), "recovered"])
        self.assertEqual([c.args[-1] for c in self.pc.call_args_list][1], 256)
        self.assertEqual((self.out / "001_a.en.txt").read_text(encoding="utf-8"), "recovered\n")

    def test_context_overflow_twice_is_a_failure(self):
        s = self.src()
        e = RuntimeError("exceeds context")
        self.run_q([s], [e, e])
        self.assertFalse((self.out / "001_a.en.txt").exists())
        self.assertIn("Context overflow. Split this scene smaller.", self.app.logs)
        self.assertTrue(self.last_log().endswith("ok=0 skip=0 fail=1"))

    def test_transient_error_cools_45s_and_retries_once(self):
        s = self.src()
        self.run_q([s], [RuntimeError("HTTP 429: slow down"), "fine"])
        self.assertEqual(self.pc.call_count, 2)
        self.assertEqual(self.app.pauses[0], 45)
        self.assertEqual((self.out / "001_a.en.txt").read_text(encoding="utf-8"), "fine\n")

    def test_transient_error_twice_fails_with_second_message_and_long_pause(self):
        s = self.src()
        self.run_q([s], [RuntimeError("timed out"), RuntimeError("HTTP 429 again")], pause=1)
        joined = "\n".join(self.app.logs)
        self.assertIn("FAIL 001_a.txt: HTTP 429 again", joined)
        self.assertEqual(self.app.pauses, [45, 20])    # cool-down then max(pause, 20)

    def test_other_error_does_not_retry(self):
        self.run_q([self.src()], [RuntimeError("HTTP 401: bad key")])
        self.assertEqual(self.pc.call_count, 1)

    def test_empty_completion_is_a_failure(self):
        self.run_q([self.src()], ["   \n"])
        self.assertIn("FAIL 001_a.txt: empty completion", self.app.logs)
        self.assertFalse((self.out / "001_a.en.txt").exists())

    def test_three_failures_in_a_row_stop_the_queue(self):
        files = [self.src(f"{i}_s.txt") for i in range(5)]
        self.run_q(files, [RuntimeError("HTTP 500: x")] * 5)
        self.assertEqual(self.pc.call_count, 3)
        self.assertIn("Three API faults in a row. Stopping.", self.app.logs)
        self.assertTrue(self.last_log().endswith("ok=0 skip=0 fail=3"))

    def test_success_resets_failure_streak(self):
        files = [self.src(f"{i}_s.txt") for i in range(4)]
        e = RuntimeError("HTTP 500: x")
        self.run_q(files, [e, e, "good", e])
        self.assertEqual(self.pc.call_count, 4)
        self.assertTrue(self.last_log().endswith("ok=1 skip=0 fail=3"))

    def test_stop_event_halts_before_first_file(self):
        self.app.stop_event.set()
        self.run_q([self.src()], [])
        self.pc.assert_not_called()
        self.assertIn("Stopped.", self.app.logs)

    def test_empty_lock_file_does_not_stop_the_queue(self):
        self.write("lock/glossary.txt", b"")
        self.write("lock/prompt.txt", "P")
        self.run_q([self.src()], ["ok"], lock_dir=self.tmp / "lock")
        self.assertEqual(self.pc.call_args.args[3], "## prompt.txt\nP")
        self.assertTrue(self.last_log().endswith("ok=1 skip=0 fail=0"))

    def test_worker_exception_is_logged_not_raised(self):
        with mock.patch.object(m, "build_system", side_effect=RuntimeError("disk gone")), \
                mock.patch.object(m, "post_chat") as pc:
            self.app.run([self.src()], self.out)
        pc.assert_not_called()
        self.assertEqual(self.last_log(), "Queue aborted: RuntimeError: disk gone")

    def test_zero_pause_skips_nothing_but_still_calls_pause(self):
        self.run_q([self.src()], ["ok"], pause=0)
        self.assertEqual(self.app.pauses, [0])


if __name__ == "__main__":
    unittest.main()
