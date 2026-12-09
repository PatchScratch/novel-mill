"""novel-mill takes its shared logic from translation_core. These tests pin the wiring: where the
package is found, that the tabs use the shared objects (not private copies), and the output
standard (UTF-8, LF, settings JSON form)."""
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from helpers import ROOT, TempDirCase, local_mod, mill_mod, series

ws = series()
m = mill_mod()
lm = local_mod()
import wn_core  # noqa: E402
from translation_core import llm, lock, textio, tokens  # noqa: E402


class Discovery(unittest.TestCase):
    def test_core_is_importable_and_reexported(self):
        self.assertIs(wn_core.llm, llm)
        self.assertIs(wn_core.textio, textio)
        self.assertTrue(wn_core.ensure_core().__name__ == "translation_core")

    def test_missing_core_gives_a_clear_error(self):
        with tempfile.TemporaryDirectory() as td, \
                mock.patch.dict(sys.modules, {"translation_core": None}), \
                mock.patch.object(wn_core, "candidate_dirs", return_value=[Path(td) / "nope"]):
            with self.assertRaises(wn_core.CoreMissing) as cm:
                wn_core.ensure_core()
        msg = str(cm.exception)
        self.assertIsInstance(cm.exception, ImportError)
        self.assertIn("pip install -e", msg)
        self.assertIn("TRANSLATION_CORE_PATH", msg)
        self.assertIn("nope", msg)

    def test_env_var_folder_is_found_and_appended_not_prepended(self):
        with tempfile.TemporaryDirectory() as td:
            pkg = Path(td) / "translation_core"
            pkg.mkdir()
            (pkg / "__init__.py").write_text("MARK = 1\n", encoding="utf-8")
            saved = dict(sys.modules)
            try:
                for k in [k for k in sys.modules if k == "translation_core" or k.startswith("translation_core.")]:
                    del sys.modules[k]
                clean = [p for p in sys.path if not (Path(p or ".") / "translation_core" / "__init__.py").is_file()]
                with mock.patch.dict("os.environ", {wn_core.ENV_VAR: td}), \
                        mock.patch.object(sys, "path", clean):
                    mod = wn_core.ensure_core()
                    self.assertEqual(mod.MARK, 1)
                    self.assertEqual(sys.path[-1], td)
            finally:
                sys.modules.clear()
                sys.modules.update(saved)

    def test_candidates_env_then_sibling_checkout_then_vendor(self):
        with mock.patch.dict("os.environ", {wn_core.ENV_VAR: "/x/core"}):
            c = wn_core.candidate_dirs()
        self.assertEqual(c[0], Path("/x/core"))
        self.assertEqual(c[1], ROOT.parent / "translation-core")
        self.assertEqual(c[2], ROOT / "vendor")

    def test_frame_sibling_check_lists_wn_core(self):
        self.assertIn(("wn_core.py", "def ensure_core"), lm.REQUIRED)


class SharedObjectsNotCopies(unittest.TestCase):
    def test_text_io_is_core(self):
        self.assertIs(ws.read_text, textio.read_text)
        self.assertIs(ws.write_text, textio.write_text)
        self.assertIs(ws.write_json, textio.write_json)
        self.assertIs(ws.cjk_count, textio.cjk_count)

    def test_lock_prompt_and_client_are_core(self):
        self.assertIs(m.build_system, lock.build_system)
        self.assertEqual(m.FALLBACK_SYSTEM, lock.FALLBACK_SYSTEM)
        self.assertEqual((m.USER_PREFIX, m.USER_SUFFIX), (lock.USER_PREFIX, lock.USER_SUFFIX))
        self.assertIs(m.is_local_api, llm.is_local_api)
        self.assertEqual(m.PROVIDER_NAMES, llm.PRESET_NAMES)
        for name, p in llm.PRESETS.items():
            self.assertEqual(m.PROVIDERS[name], {"api": p.api, "model": p.model})
        self.assertEqual(m.infer_provider("http://127.0.0.1:11434/v1"), "Ollama")

    def test_make_client_is_a_core_client_using_the_patchable_opener(self):
        c = m.make_client("http://h:1/v1/", "SECRETKEY123", "mdl", 7)
        self.assertIsInstance(c, llm.ChatClient)
        self.assertEqual((c.base, c.model, c.timeout), ("http://h:1/v1", "mdl", 7))
        self.assertIn("key=set", repr(c))
        self.assertNotIn("SECRETKEY123", repr(c))                  # repr never shows the key

    def test_ping_lists_models_through_the_client(self):
        class R:
            def __enter__(s): return s
            def __exit__(s, *a): return False
            def read(s): return json.dumps({"data": [{"id": "a"}, {"id": "b"}]}).encode()
        with mock.patch.object(m, "urlopen", return_value=R()) as uo:
            ids = m.make_client("http://h:1/v1", "k", "", 8).list_models()
        self.assertEqual(ids, ["a", "b"])
        self.assertTrue(uo.call_args.args[0].full_url.endswith("/v1/models"))
        self.assertEqual(uo.call_args.kwargs, {"timeout": 8})

    def test_themes_are_the_core_palette(self):
        for mode in ("dark", "light"):
            self.assertEqual(lm.THEMES[mode], tokens.app_palette("novel-mill", mode))
        self.assertIs(lm.tokens, tokens)

    def test_no_private_copies_left_in_the_sources(self):
        mill = (ROOT / "wn-scene-mill.py").read_text(encoding="utf-8")
        series_src = (ROOT / "wn_series.py").read_text(encoding="utf-8")
        local = (ROOT / "wn-local-mill.py").read_text(encoding="utf-8")
        self.assertNotIn("HTTPError", mill)          # error mapping now lives in llm.ChatClient
        self.assertNotIn("Request(", mill)
        self.assertNotIn("Japanese-to-English web novel translator", mill)
        self.assertNotIn("Output the English translation", mill)
        self.assertNotIn("def cjk_count", series_src)
        self.assertNotIn("cp932", series_src)
        self.assertEqual(re.findall(r"#[0-9a-fA-F]{6}", local.split("UI = {")[0]), [])


class AppearanceSetting(TempDirCase):
    """Dark / Light / System: stored in ui.json, resolved by translation_core.appearance."""

    def test_core_module_is_reexported(self):
        from translation_core import appearance
        self.assertIs(wn_core.appearance, appearance)
        self.assertIs(lm.appearance, appearance)

    def test_every_mode_round_trips_through_ui_json(self):
        for mode in ("system", "dark", "light"):
            lm.save_ui_settings({"appearance": mode, "ui_lang": "en", "book_folder": ""})
            self.assertEqual(lm.load_ui_settings()["appearance"], mode)
            raw = json.loads(lm.ui_settings_path().read_text(encoding="utf-8"))
            self.assertEqual(raw["appearance"], mode)

    def test_default_is_system_and_junk_or_odd_case_is_repaired(self):
        self.assertEqual(lm.load_ui_settings()["appearance"], "system")            # no file yet
        for stored, want in (("DARK", "dark"), (" light ", "light"), ("black", "system"), (None, "system"), (7, "system")):
            lm.save_ui_settings({"appearance": stored})
            self.assertEqual(lm.load_ui_settings()["appearance"], want, stored)

    def test_resolution_of_each_mode(self):
        with mock.patch.object(lm, "system_scheme", return_value="dark"):
            self.assertEqual([lm.resolve_theme(m) for m in ("system", "dark", "light")], ["dark", "dark", "light"])
        with mock.patch.object(lm, "system_scheme", return_value="light"):
            self.assertEqual([lm.resolve_theme(m) for m in ("system", "dark", "light")], ["light", "dark", "light"])

    def test_selector_labels_and_order(self):
        from translation_core import appearance
        self.assertEqual(tuple(appearance.LABELS[m] for m in appearance.MODES), ("System", "Dark", "Light"))
        src = (ROOT / "wn-local-mill.py").read_text(encoding="utf-8")
        self.assertIn("SegmentedToggle(look_row, values=tuple(appearance.LABELS[m] for m in appearance.MODES))", src)
        self.assertIn("follow_system", src)                  # System repaints when the OS changes
        self.assertEqual(lm.FOLLOW_SYSTEM_MS, 15000)


class OutputStandard(TempDirCase):
    def test_settings_json_form(self):
        m.save_mill_settings({"model": "モデル"})
        raw = m.mill_settings_path().read_bytes()
        self.assertEqual(raw, '{\n  "model": "モデル"\n}\n'.encode("utf-8"))
        lm.save_ui_settings({"ui_lang": "ja"})
        self.assertEqual(lm.ui_settings_path().read_bytes(), b'{\n  "ui_lang": "ja"\n}\n')

    def test_tab_outputs_are_utf8_lf_even_for_crlf_input(self):
        out = self.tmp / "out"
        out.mkdir()
        (out / "001.en.txt").write_bytes("a\r\nb\r\n".encode("utf-8"))
        n, dest = ws.stitch_en_texts(out, self.tmp / "english_full.txt")
        data = dest.read_bytes()
        self.assertEqual(n, 1)
        self.assertNotIn(b"\r", data)
        self.assertTrue(data.endswith(b"\n"))
        self.assertFalse(data.startswith(b"\xef\xbb\xbf"))

    def test_split_rules_json_goes_through_write_json(self):
        split = __import__("helpers").split_mod()
        dest = self.tmp / "rules.json"
        split.save_user_rules(dest)
        raw = dest.read_bytes()
        self.assertTrue(raw.endswith(b"}\n"))
        self.assertNotIn(b"\r", raw)
        self.assertIn("heading_max_len", json.loads(raw))


if __name__ == "__main__":
    unittest.main()
