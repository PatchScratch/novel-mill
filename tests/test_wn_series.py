"""Characterisation tests for wn_series.py: text codecs, book-folder layout, OCR stitching, helpers."""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

from helpers import TempDirCase, series

ws = series()


class ReadText(TempDirCase):
    def test_utf8_plain(self):
        p = self.write("a.txt", "こんにちは\n")
        self.assertEqual(ws.read_text(p), "こんにちは\n")

    def test_utf8_bom_is_stripped(self):
        p = self.write("a.txt", b"\xef\xbb\xbf" + "漢字".encode("utf-8"))
        self.assertEqual(ws.read_text(p), "漢字")

    def test_cp932_fallback(self):
        p = self.write("a.txt", "吾輩は猫である。名前はまだ無い。".encode("cp932"))
        self.assertEqual(ws.read_text(p), "吾輩は猫である。名前はまだ無い。")

    def test_utf16_with_bom(self):
        p = self.write("a.txt", "こんにちは".encode("utf-16"))
        self.assertEqual(ws.read_text(p), "こんにちは")

    def test_utf16_le_without_bom_ascii_start(self):
        # heuristic in read_text: second byte of ASCII-first UTF-16LE is NUL
        p = self.write("a.txt", "AB日本語テキスト".encode("utf-16-le"))
        self.assertEqual(ws.read_text(p), "AB日本語テキスト")

    def test_empty_file_raises(self):
        p = self.write("a.txt", b"")
        with self.assertRaises(ValueError) as cm:
            ws.read_text(p)
        self.assertIn("is empty", str(cm.exception))

    def test_binary_nul_garbage_raises(self):
        p = self.write("a.txt", b"\x00\x01\x02" * 400)
        with self.assertRaises(ValueError):
            ws.read_text(p)

    def test_crlf_is_kept_by_reader(self):
        # read_text does not normalise line endings; write_text does
        p = self.write("a.txt", b"a\r\nb\r\n")
        self.assertEqual(ws.read_text(p), "a\r\nb\r\n")


class WriteText(TempDirCase):
    def test_creates_parents_and_normalises_newlines(self):
        dest = self.tmp / "x" / "y" / "z.txt"
        ws.write_text(dest, "a\r\nb\rc\n")
        self.assertEqual(dest.read_bytes(), b"a\nb\nc\n")

    def test_writes_utf8_without_bom(self):
        dest = self.tmp / "z.txt"
        ws.write_text(dest, "日本語")
        self.assertEqual(dest.read_bytes(), "日本語".encode("utf-8"))


class SafeStem(unittest.TestCase):
    def test_basic_cases(self):
        self.assertEqual(ws.safe_stem("Chapter 1: The Start", "x"), "Chapter_1_The_Start")
        self.assertEqual(ws.safe_stem("a/b\\c?d", "x"), "abcd")
        self.assertEqual(ws.safe_stem("   ", "fallback"), "fallback")
        self.assertEqual(ws.safe_stem("...", "fb"), "fb")

    def test_aozora_and_html_markup_removed(self):
        self.assertEqual(ws.safe_stem("［＃「章」は大見出し］序章", "x"), "序章")
        self.assertEqual(ws.safe_stem("<b>Bold</b> Title", "x"), "Bold_Title")
        self.assertEqual(ws.safe_stem("漢字《かんじ》", "x"), "漢字かんじ")

    def test_truncates_to_42(self):
        out = ws.safe_stem("a" * 100, "x")
        self.assertEqual(out, "a" * 42)

    def test_truncation_strips_trailing_separator(self):
        out = ws.safe_stem("a" * 41 + " tail", "x")
        self.assertEqual(out, "a" * 41)


class NatKey(unittest.TestCase):
    def test_numeric_order(self):
        names = ["10_b.txt", "2_a.txt", "1_c.txt"]
        got = sorted((Path(n) for n in names), key=ws.nat_key)
        self.assertEqual([p.name for p in got], ["1_c.txt", "2_a.txt", "10_b.txt"])

    def test_case_insensitive(self):
        got = sorted([Path("B1.txt"), Path("a1.txt")], key=ws.nat_key)
        self.assertEqual([p.name for p in got], ["a1.txt", "B1.txt"])


class StripPageNumbers(unittest.TestCase):
    def test_removes_page_markers_keeps_prose_and_image_marks(self):
        text = "本文一\n[0017]\n［12］\n- 17 -\n42\n⸻\n本文二\n[image: a.jpg]\n"
        out = ws.strip_page_numbers(text)
        self.assertEqual(out, "本文一\n本文二\n[image: a.jpg]\n")

    def test_removes_aozora_pagebreak_token_but_keeps_line(self):
        out = ws.strip_page_numbers("前\n［＃改ページ］\n後\n")
        # the token is deleted, leaving an empty line between the paragraphs
        self.assertEqual(out, "前\n\n後\n")

    def test_collapses_blank_runs_and_ends_with_single_newline(self):
        out = ws.strip_page_numbers("a\n\n\n\n\nb")
        self.assertEqual(out, "a\n\nb\n")

    def test_fullwidth_digit_page_is_removed(self):
        self.assertEqual(ws.strip_page_numbers("a\n１２\nb"), "a\nb\n")

    def test_number_inside_sentence_is_kept(self):
        self.assertEqual(ws.strip_page_numbers("彼は12人いた\n"), "彼は12人いた\n")


class CjkCount(unittest.TestCase):
    def test_counts_kana_kanji_halfwidth_katakana(self):
        self.assertEqual(ws.cjk_count("ab日本語かなカナｱ"), 8)
        self.assertEqual(ws.cjk_count("hello 123"), 0)

    def test_punctuation_not_counted(self):
        self.assertEqual(ws.cjk_count("。、「」"), 0)


class Layout(TempDirCase):
    def test_series_layout_names(self):
        lay = ws.series_layout(self.tmp / "book")
        root = self.tmp / "book"
        self.assertEqual(lay["series"], root)
        self.assertEqual(lay["raw"], root / "raw_full.txt")
        self.assertEqual(lay["in_dir"], root / "in")
        self.assertEqual(lay["out_dir"], root / "out")
        self.assertEqual(lay["images"], root / "images")
        self.assertEqual(lay["ocr"], root / "ocr")
        self.assertEqual(lay["lock"], root / "lock")

    def test_ensure_dirs_creates_all_but_lock(self):
        lay = ws.series_layout(self.tmp / "book")
        ws.ensure_dirs(lay)
        for k in ("in_dir", "out_dir", "images", "ocr"):
            self.assertTrue(lay[k].is_dir(), k)
        self.assertFalse(lay["lock"].exists())  # lock files are the user's, never auto-created

    def test_infer_series_root_from_leaf_dirs(self):
        root = self.tmp / "book"
        for leaf in ("in", "out", "ocr", "images", "lock"):
            (root / leaf).mkdir(parents=True)
        for leaf in ("in", "out", "images", "lock"):
            self.assertEqual(ws.infer_series_root(root / leaf), root)
        self.assertEqual(ws.infer_series_root(root / "ocr"), root)

    def test_infer_series_root_images_ocr_nested(self):
        root = self.tmp / "book"
        (root / "images" / "ocr").mkdir(parents=True)
        self.assertEqual(ws.infer_series_root(root / "images" / "ocr"), root)

    def test_infer_series_root_from_file_path(self):
        root = self.tmp / "book"
        (root / "in").mkdir(parents=True)
        self.assertEqual(ws.infer_series_root(root / "in" / "001.txt"), root)
        self.assertEqual(ws.infer_series_root(root / "book.epub"), root)

    def test_infer_series_root_blank_and_none(self):
        self.assertIsNone(ws.infer_series_root(None, "", "   "))

    def test_infer_series_root_first_usable_wins(self):
        a = self.tmp / "a"
        a.mkdir()
        self.assertEqual(ws.infer_series_root(None, a), a)


class Stitch(TempDirCase):
    def test_stitch_ocr_orders_naturally_and_labels_pages(self):
        ocr = self.tmp / "ocr"
        self.write("ocr/p10.ocr.txt", "ten\n")
        self.write("ocr/p2.ocr.txt", "two\n")
        self.write("ocr/p3.ocr.txt", "   \n")  # blank pages are skipped
        n, dest = ws.stitch_ocr_texts(ocr, self.tmp / "raw_full.txt")
        self.assertEqual(n, 2)
        self.assertEqual(dest.read_text(encoding="utf-8"), "[p2]\ntwo" + ws.SEP + "[p10]\nten\n")

    def test_stitch_ocr_plain_txt_uses_stem(self):
        self.write("ocr/a.txt", "x")
        n, dest = ws.stitch_ocr_texts(self.tmp / "ocr", self.tmp / "out.txt")
        self.assertEqual(dest.read_text(encoding="utf-8"), "[a]\nx\n")

    def test_stitch_ocr_empty_dir_raises(self):
        (self.tmp / "ocr").mkdir()
        with self.assertRaises(FileNotFoundError):
            ws.stitch_ocr_texts(self.tmp / "ocr", self.tmp / "raw.txt")

    def test_stitch_en_joins_shards_skips_reserved_names_and_dest(self):
        self.write("out/2_b.en.txt", "B\n")
        self.write("out/1_a.en.txt", "A\n")
        self.write("out/10_c.en.txt", "C\n")
        self.write("out/raw_full.txt", "RAW")  # not .en.txt anyway
        self.write("out/full.en.txt", "OLD COMBINED")  # in SKIP_COMBINE
        dest = self.tmp / "out" / "english_full.txt"
        n, d = ws.stitch_en_texts(self.tmp / "out", dest)
        self.assertEqual(n, 3)
        self.assertEqual(d.read_text(encoding="utf-8"), "A\n\nB\n\nC\n")

    def test_stitch_en_no_shards_raises(self):
        (self.tmp / "out").mkdir()
        with self.assertRaises(FileNotFoundError):
            ws.stitch_en_texts(self.tmp / "out", self.tmp / "x.txt")


class TidyOcr(unittest.TestCase):
    def test_removes_spaces_between_japanese_chars(self):
        self.assertEqual(ws.tidy_ocr("日 本 語 の 文"), "日本語の文")

    def test_removes_space_between_jp_and_latin_digits(self):
        self.assertEqual(ws.tidy_ocr("第 3 章 ABC 日本"), "第3章ABC日本")

    def test_punctuation_spacing(self):
        self.assertEqual(ws.tidy_ocr("「 こんにちは 」 。"), "「こんにちは」。")

    def test_collapses_blank_runs_and_ideographic_space(self):
        self.assertEqual(ws.tidy_ocr("a\u3000b\n\n\n\nc"), "a b\n\nc")


class FolderImages(TempDirCase):
    def test_lists_images_recursively_excluding_ocr_dir(self):
        self.write("b/images/p2.png", b"x")
        self.write("b/images/p10.png", b"x")
        self.write("b/images/readme.txt", "no")
        self.write("b/ocr/p1.png", b"x")  # inside ocr/: excluded
        got = ws.folder_images(self.tmp / "b")
        self.assertEqual([p.name for p in got], ["p2.png", "p10.png"])

    def test_missing_folder(self):
        self.assertEqual(ws.folder_images(self.tmp / "nope"), [])


class OcrImageSelection(TempDirCase):
    """ocr_image: attempt order and scoring, with Tesseract fully mocked (no binary needed)."""

    def setUp(self):
        super().setUp()
        self.img = self.write("page.png", b"not really an image")
        ws._LANG_CACHE.clear()
        self.addCleanup(ws._LANG_CACHE.clear)

    def test_non_image_extension_returns_empty(self):
        txt = self.write("a.txt", "x")
        self.assertEqual(ws.ocr_image("tess", txt, "jpn"), "")

    def test_auto_stops_after_good_vertical_result(self):
        calls = []

        def fake(tess, work, lang, psm):
            calls.append((lang, psm))
            return "日" * 50

        with mock.patch.object(ws, "tess_langs", return_value={"jpn", "jpn_vert"}), \
                mock.patch.object(ws, "_tess_once", side_effect=fake):
            out = ws.ocr_image("tess", self.img, "jpn")
        self.assertEqual(out, "日" * 50)
        self.assertEqual(calls, [("jpn_vert+jpn", "5")])

    def test_auto_tries_everything_when_text_is_poor(self):
        calls = []

        def fake(tess, work, lang, psm):
            calls.append((lang, psm))
            return "abc"

        with mock.patch.object(ws, "tess_langs", return_value={"jpn", "jpn_vert"}), \
                mock.patch.object(ws, "_tess_once", side_effect=fake):
            ws.ocr_image("tess", self.img, "jpn")
        self.assertEqual(calls, [("jpn_vert+jpn", "5"), ("jpn_vert", "5"), ("jpn", "5"),
                                 ("jpn", "6"), ("jpn", "4")])

    def test_missing_jpn_vert_is_skipped(self):
        calls = []
        with mock.patch.object(ws, "tess_langs", return_value={"jpn"}), \
                mock.patch.object(ws, "_tess_once", side_effect=lambda t, w, l, p: calls.append((l, p)) or "x"):
            ws.ocr_image("tess", self.img, "jpn")
        self.assertEqual(calls, [("jpn", "5"), ("jpn", "6"), ("jpn", "4")])

    def test_horizontal_mode_uses_psm6_first_and_stops_on_text(self):
        calls = []
        with mock.patch.object(ws, "tess_langs", return_value={"jpn"}), \
                mock.patch.object(ws, "_tess_once", side_effect=lambda t, w, l, p: calls.append((l, p)) or "text"):
            ws.ocr_image("tess", self.img, "jpn", mode="horizontal")
        self.assertEqual(calls, [("jpn", "6")])

    def test_all_attempts_failing_raises_with_image_name(self):
        with mock.patch.object(ws, "tess_langs", return_value={"jpn"}), \
                mock.patch.object(ws, "_tess_once", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError) as cm:
                ws.ocr_image("tess", self.img, "jpn")
        self.assertIn("page.png: boom", str(cm.exception))

    def test_ocr_images_writes_files_and_collects_errors(self):
        good = self.write("images/a.png", b"x")
        bad = self.write("images/b.png", b"x")

        def fake(tess, image, lang, mode="auto"):
            if image.name == "b.png":
                raise RuntimeError("nope")
            return "日本語"

        with mock.patch.object(ws, "ocr_image", side_effect=fake):
            written, errors = ws.ocr_images([good, bad], "tess", "jpn", self.tmp / "ocr")
        self.assertEqual(list(written), ["a.png"])
        self.assertEqual((self.tmp / "ocr" / "a.ocr.txt").read_text(encoding="utf-8"), "日本語\n")
        self.assertEqual(errors, ["b.png: nope"])


class FindTesseract(TempDirCase):
    def test_explicit_existing_file_wins(self):
        fake = self.write("bin/tesseract", "#!/bin/sh\n")
        self.assertEqual(ws.find_tesseract(str(fake)), str(fake))

    def test_nothing_found_returns_none(self):
        with mock.patch.object(ws.shutil, "which", return_value=None), \
                mock.patch.object(ws.Path, "is_file", return_value=False):
            self.assertIsNone(ws.find_tesseract("definitely-not-installed"))


class ConfigDirAndVersion(TempDirCase):
    @unittest.skipIf(sys.platform == "win32", "Linux layout")
    def test_config_dir_uses_xdg(self):
        self.assertEqual(ws.config_dir(), self.cfg_home / "novel_mill")

    @unittest.skipIf(sys.platform == "win32", "Linux layout")
    def test_config_dir_falls_back_to_home_config(self):
        os.environ.pop("XDG_CONFIG_HOME")
        self.assertEqual(ws.config_dir(), Path.home() / ".config" / "novel_mill")

    def test_app_version_matches_version_file(self):
        v = (Path(ws.__file__).parent / "VERSION").read_text(encoding="utf-8").strip()
        self.assertEqual(ws.app_version(), v)


if __name__ == "__main__":
    unittest.main()
