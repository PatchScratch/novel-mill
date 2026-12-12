"""Characterisation tests for wn-local-mill.py: theme tables, UI strings, ui.json settings,
sibling-module checks. No Tk root is created (apply_theme / SegmentedToggle are GUI-only)."""
import json
import re
import sys
import unittest
from unittest import mock

from helpers import ROOT, TempDirCase, local_mod

lm = local_mod()

HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


class Themes(unittest.TestCase):
    def test_both_themes_have_same_keys_and_valid_hex(self):
        self.assertEqual(set(lm.THEMES), {"dark", "light"})
        self.assertEqual(set(lm.THEMES["dark"]), set(lm.THEMES["light"]))
        for name, table in lm.THEMES.items():
            for k, v in table.items():
                self.assertRegex(v, HEX, f"{name}.{k}")

    def test_expected_token_names(self):
        self.assertEqual(set(lm.THEMES["dark"]), {
            "window", "pane", "text", "disabled", "accent", "accent_text", "button", "button_hover",
            "input", "border", "handle", "accent_hover", "danger"})

    def test_pinned_accent_values(self):
        # NovelNotifier Material 3 green (novel-design tokens), no longer the old blue #1f6aa5 / #3b8ed0
        self.assertEqual(lm.THEMES["dark"]["accent"].lower(), "#9ccc78")
        self.assertEqual(lm.THEMES["dark"]["window"].lower(), "#10140e")

    def test_resolve_theme(self):
        with mock.patch.object(lm, "system_scheme", side_effect=AssertionError("explicit modes never detect")):
            self.assertEqual(lm.resolve_theme("light"), "light")
            self.assertEqual(lm.resolve_theme("dark"), "dark")
        with mock.patch.object(lm, "system_scheme", return_value="light"):
            self.assertEqual(lm.resolve_theme("system"), "light")
            self.assertEqual(lm.resolve_theme("bogus"), "light")       # junk means System
        with mock.patch.object(lm, "system_scheme", return_value="dark"):
            self.assertEqual(lm.resolve_theme("system"), "dark")
            self.assertEqual(lm.resolve_theme("bogus"), "dark")

    def test_system_scheme_uses_core_detection(self):
        with mock.patch.object(lm.appearance, "detect_system_scheme", return_value="dark") as d:
            self.assertEqual(lm.system_scheme(), "dark")
        d.assert_called_once()
        with mock.patch.object(sys, "platform", "linux"), \
                mock.patch.object(lm.appearance, "_run", return_value=None), \
                mock.patch.object(lm.appearance, "_gtk_settings_ini", return_value={}), \
                mock.patch.dict("os.environ", {"GTK_THEME": ""}):
            self.assertEqual(lm.system_scheme(), "light")              # unknown OS setting -> light


class UiStrings(unittest.TestCase):
    def test_every_entry_is_a_ja_en_pair(self):
        for key, pair in lm.UI.items():
            self.assertEqual(len(pair), 2, key)
        self.assertEqual(len(lm.UI["tabs"][0]), len(lm.UI["tabs"][1]))

    def test_lookup(self):
        self.assertEqual(lm._ui("browse", "en"), "Browse")
        self.assertEqual(lm._ui("browse", "ja"), "参照")
        self.assertEqual(lm._ui("browse", "fr"), "参照")   # anything but "en" falls back to Japanese
        with self.assertRaises(KeyError):
            lm._ui("missing", "en")

    def test_folder_convention_is_documented_in_hint(self):
        hint = lm.UI["hint"][1]
        for name in ("raw_full.txt", "in\\", "out\\", "images\\", "ocr\\", "lock\\",
                     "prompt.txt", "glossary.txt", "voices.txt"):
            self.assertIn(name, hint)


class UiSettings(TempDirCase):
    def test_path_on_linux(self):
        with mock.patch.object(sys, "platform", "linux"):
            self.assertEqual(lm.ui_settings_path(), self.config_dir / "ui.json")

    def test_path_on_windows_uses_appdata_novelmill(self):
        with mock.patch.object(sys, "platform", "win32"):
            self.assertEqual(lm.ui_settings_path(), self.cfg_home / "NovelMill" / "ui.json")

    def test_defaults_when_missing(self):
        self.assertEqual(lm.load_ui_settings(), {"appearance": "system", "ui_lang": "en", "book_folder": ""})

    def test_saved_values_are_loaded_and_extra_keys_kept(self):
        lm.save_ui_settings({"appearance": "light", "ui_lang": "ja", "book_folder": "/b", "extra": 1})
        self.assertEqual(lm.load_ui_settings(),
                         {"appearance": "light", "ui_lang": "ja", "book_folder": "/b", "extra": 1})

    def test_invalid_values_reset_to_defaults(self):
        lm.save_ui_settings({"appearance": "neon", "ui_lang": "de"})
        got = lm.load_ui_settings()
        self.assertEqual((got["appearance"], got["ui_lang"]), ("system", "en"))

    def test_corrupt_and_non_dict_files(self):
        p = lm.ui_settings_path()
        p.parent.mkdir(parents=True)
        p.write_text("{oops", encoding="utf-8")
        self.assertEqual(lm.load_ui_settings()["appearance"], "system")
        p.write_text(json.dumps(["x"]), encoding="utf-8")
        self.assertEqual(lm.load_ui_settings()["ui_lang"], "en")

    def test_save_keeps_unicode_and_swallows_errors(self):
        lm.save_ui_settings({"book_folder": "作品"})
        self.assertIn("作品", lm.ui_settings_path().read_text(encoding="utf-8"))
        with mock.patch.object(lm.textio, "write_json", side_effect=OSError):
            lm.save_ui_settings({"a": 1})


class AppFiles(unittest.TestCase):
    def test_app_dir_and_version(self):
        self.assertEqual(lm.app_dir(), ROOT)
        self.assertEqual(lm.read_version(), (ROOT / "VERSION").read_text(encoding="utf-8").strip())
        self.assertRegex(lm.__version__, r"^\d+\.\d+\.\d+")

    def test_frozen_app_dir_uses_meipass(self):
        with mock.patch.object(sys, "frozen", True, create=True), \
                mock.patch.object(sys, "_MEIPASS", "/tmp/bundle", create=True):
            self.assertEqual(str(lm.app_dir()), "/tmp/bundle")

    def test_version_falls_back_when_file_unreadable(self):
        with mock.patch.object(lm.Path, "read_text", side_effect=OSError):
            self.assertEqual(lm.read_version(), "0.0.0")

    def test_sibling_check_passes_in_the_repo(self):
        lm._require_frame_siblings()   # raises SystemExit if a sibling is missing/stale

    def test_sibling_check_reports_missing_and_stale(self):
        td = ROOT / "tests"            # a folder that has none of the siblings
        with mock.patch.object(lm, "app_dir", return_value=td):
            with self.assertRaises(SystemExit) as cm:
                lm._require_frame_siblings()
        self.assertIn("wn_series.py missing", str(cm.exception))
        self.assertIn("wn-scene-mill.py missing", str(cm.exception))

    def test_load_sibling_missing_file(self):
        with self.assertRaises(SystemExit) as cm:
            lm._load_sibling("x_mod", "does-not-exist.py")
        self.assertIn("Missing", str(cm.exception))

    def test_load_sibling_need_attribute(self):
        mod = lm._load_sibling("wn_series_again", "wn_series.py", need="series_layout")
        self.assertTrue(hasattr(mod, "series_layout"))
        sys.modules.pop("wn_series_again", None)
        with self.assertRaises(SystemExit) as cm:
            lm._load_sibling("wn_series_again", "wn_series.py", need="NopeApp")
        sys.modules.pop("wn_series_again", None)
        self.assertIn("has no NopeApp", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
