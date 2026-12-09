"""Characterisation tests for wn-epub-extract.py. EPUB fixtures are built in the test (zipfile)."""
import unittest
import zipfile
from pathlib import Path

from helpers import TempDirCase, extract_mod

ex = extract_mod()

CONTAINER = (
    '<?xml version="1.0"?>'
    '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
    '<rootfiles><rootfile full-path="OEBPS/package.opf" media-type="application/oebps-package+xml"/>'
    "</rootfiles></container>"
)


def xhtml(body: str, title: str = "t") -> str:
    return ('<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml">'
            f"<head><title>{title}</title></head><body>{body}</body></html>")


def make_epub(path: Path, chapters, *, nav=True, ncx=False, images=None, encryption=None, title="本のタイトル"):
    """chapters: list of (file_name, xhtml_text). Returns path."""
    images = images or {}
    manifest = []
    spine = []
    for i, (name, _) in enumerate(chapters):
        manifest.append(f'<item id="c{i}" href="{name}" media-type="application/xhtml+xml"/>')
        spine.append(f'<itemref idref="c{i}"/>')
    if nav:
        manifest.append('<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>')
    if ncx:
        manifest.append('<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>')
    for j, name in enumerate(images):
        manifest.append(f'<item id="img{j}" href="{name}" media-type="image/jpeg"/>')
    opf = ('<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
           f'<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>{title}</dc:title></metadata>'
           f'<manifest>{"".join(manifest)}</manifest><spine>{"".join(spine)}</spine></package>')
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        zf.writestr("META-INF/container.xml", CONTAINER)
        zf.writestr("OEBPS/package.opf", opf)
        for name, text in chapters:
            zf.writestr("OEBPS/" + name, text)
        if nav:
            links = "".join(f'<li><a href="{n}">第{i + 1}章 ナビ</a></li>' for i, (n, _) in enumerate(chapters))
            zf.writestr("OEBPS/nav.xhtml", xhtml(f'<nav epub:type="toc" xmlns:epub="http://www.idpf.org/2007/ops"><ol>{links}</ol></nav>'))
        if ncx:
            pts = "".join(
                f'<navPoint id="n{i}"><navLabel><text>NCX {i + 1}</text></navLabel><content src="{n}"/></navPoint>'
                for i, (n, _) in enumerate(chapters))
            zf.writestr("OEBPS/toc.ncx", f'<?xml version="1.0"?><ncx xmlns="http://www.daisy.org/z3986/2005/ncx/"><navMap>{pts}</navMap></ncx>')
        for name, data in images.items():
            zf.writestr("OEBPS/" + name, data)
        if encryption:
            zf.writestr("META-INF/encryption.xml", encryption)
    return path


class TextExtractor(unittest.TestCase):
    def run_parser(self, html):
        p = ex.TextExtractor()
        p.feed(html)
        p.close()
        return p

    def test_blocks_and_headings(self):
        p = self.run_parser("<h2>第一章</h2><p>本文一。</p><p>本文二。</p>")
        self.assertEqual(p.text(), "第一章\n本文一。\n本文二。\n")
        self.assertEqual(p.headings, ["第一章"])

    def test_br_splits_lines_and_whitespace_collapsed(self):
        p = self.run_parser("<p>a<br/>b\u3000\u3000c   d</p>")
        self.assertEqual(p.text(), "a\nb c d\n")

    def test_script_style_head_title_skipped(self):
        p = self.run_parser("<head><title>T</title><style>x{}</style></head><body><script>var a=1;</script><p>keep</p></body>")
        self.assertEqual(p.text(), "keep\n")

    def test_image_marker_with_alt(self):
        p = self.run_parser('<p>x<img src="../images/a.jpg?v=2#f" alt="挿絵"/></p>')
        self.assertEqual(p.text(), "x[image: a.jpg 挿絵]\n")
        self.assertEqual(p.images, ["../images/a.jpg"])

    def test_empty_gives_empty_string(self):
        self.assertEqual(self.run_parser("<p>  </p>").text(), "")

    def test_ruby_text_is_kept_inline(self):
        # <rt> content is not skipped: ruby readings are concatenated into the line
        p = self.run_parser("<p><ruby>漢字<rt>かんじ</rt></ruby>です</p>")
        self.assertEqual(p.text(), "漢字かんじです\n")


class HtmlToText(unittest.TestCase):
    def test_decodes_cp932(self):
        data = "<p>日本語のテキスト</p>".encode("cp932")
        body, heads, imgs = ex.html_to_text(data)
        self.assertEqual(body, "日本語のテキスト\n")
        self.assertEqual((heads, imgs), ([], []))

    def test_utf8_bom(self):
        body, _, _ = ex.html_to_text(b"\xef\xbb\xbf<p>x</p>")
        self.assertEqual(body, "x\n")


class PathHelpers(unittest.TestCase):
    def test_join_and_dirname(self):
        self.assertEqual(ex.join_pos("OEBPS", "text/../a.xhtml#frag"), "OEBPS/a.xhtml")
        self.assertEqual(ex.join_pos("", "a/b.xhtml?x=1"), "a/b.xhtml")
        self.assertEqual(ex.join_pos("OEBPS", "#only"), "")
        self.assertEqual(ex.join_pos("OEBPS", "a\\b.xhtml"), "OEBPS/a/b.xhtml")
        self.assertEqual(ex.dirname_pos("OEBPS/package.opf"), "OEBPS")
        self.assertEqual(ex.dirname_pos("package.opf"), "")
        self.assertEqual(ex.local("{ns}tag"), "tag")


class ExtractEpub(TempDirCase):
    def test_basic_book(self):
        epub = make_epub(self.tmp / "b.epub", [
            ("c1.xhtml", xhtml("<h2>見出し一</h2><p>" + "あ" * 30 + "</p>")),
            ("c2.xhtml", xhtml("<p>" + "い" * 30 + "</p>")),
        ])
        title, chapters, images = ex.extract_epub(epub)
        self.assertEqual(title, "本のタイトル")
        self.assertEqual([c.index for c in chapters], [1, 2])
        self.assertEqual([c.href for c in chapters], ["OEBPS/c1.xhtml", "OEBPS/c2.xhtml"])
        # nav label wins over the heading in the page
        self.assertEqual([c.title for c in chapters], ["第1章 ナビ", "第2章 ナビ"])
        self.assertTrue(all(c.include and not c.skip for c in chapters))
        self.assertEqual(images, [])

    def test_ncx_titles_when_no_nav(self):
        epub = make_epub(self.tmp / "b.epub", [("c1.xhtml", xhtml("<p>本文本文本文</p>"))], nav=False, ncx=True)
        _, chapters, _ = ex.extract_epub(epub)
        self.assertEqual(chapters[0].title, "NCX 1")

    def test_title_falls_back_to_first_heading_then_stem(self):
        epub = make_epub(self.tmp / "b.epub", [
            ("c1.xhtml", xhtml("<h1>見出し</h1><p>本文</p>")),
            ("c2.xhtml", xhtml("<p>見出しなし</p>")),
        ], nav=False)
        _, chapters, _ = ex.extract_epub(epub)
        self.assertEqual([c.title for c in chapters], ["見出し", "c2"])

    def test_front_matter_pages_are_flagged_skip_unless_long(self):
        epub = make_epub(self.tmp / "b.epub", [
            ("cover.xhtml", xhtml("<p>表紙</p>")),
            ("toc.xhtml", xhtml("<p>" + "あ" * 3000 + "</p>")),
            ("c1.xhtml", xhtml("<p>本文</p>")),
        ], nav=False)
        _, chapters, _ = ex.extract_epub(epub)
        flags = {c.href.split("/")[-1]: (c.skip, c.include) for c in chapters}
        self.assertEqual(flags["cover.xhtml"], (True, False))
        self.assertEqual(flags["toc.xhtml"], (False, True))     # >2500 chars: not skipped
        self.assertEqual(flags["c1.xhtml"], (False, True))

    def test_empty_documents_are_dropped_and_indexes_stay_contiguous(self):
        epub = make_epub(self.tmp / "b.epub", [
            ("a.xhtml", xhtml("<p>本文</p>")),
            ("blank.xhtml", xhtml("<p> </p>")),
            ("b.xhtml", xhtml("<p>続き</p>")),
        ], nav=False)
        _, chapters, _ = ex.extract_epub(epub)
        self.assertEqual([(c.index, c.href.split("/")[-1]) for c in chapters], [(1, "a.xhtml"), (2, "b.xhtml")])

    def test_no_text_raises(self):
        epub = make_epub(self.tmp / "b.epub", [("a.xhtml", xhtml("<p></p>"))], nav=False)
        with self.assertRaises(ValueError) as cm:
            ex.extract_epub(epub)
        self.assertIn("No XHTML spine documents with text", str(cm.exception))

    def test_not_a_zip_raises(self):
        p = self.write("x.epub", "plain text")
        with self.assertRaises(ValueError) as cm:
            ex.extract_epub(p)
        self.assertIn("Not a zip/EPUB", str(cm.exception))

    def test_adobe_drm_is_refused(self):
        enc = ('<encryption xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
               '<EncryptedData><CipherData><CipherReference URI="OEBPS/c1.xhtml"/></CipherData></EncryptedData>'
               "</encryption>")
        epub = make_epub(self.tmp / "b.epub", [("c1.xhtml", xhtml("<p>x</p>"))], encryption=enc)
        with self.assertRaises(ValueError) as cm:
            ex.extract_epub(epub)
        self.assertIn("DRM-encrypted (1 files, Adobe AES)", str(cm.exception))

    def test_font_obfuscation_is_also_treated_as_encryption(self):
        # encryption.xml with any EncryptedData is refused, even IDPF font obfuscation
        enc = ('<encryption xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
               '<EncryptedData><EncryptionMethod Algorithm="http://www.idpf.org/2008/embedding"/>'
               '<CipherData><CipherReference URI="OEBPS/f.otf"/></CipherData></EncryptedData></encryption>')
        epub = make_epub(self.tmp / "b.epub", [("c1.xhtml", xhtml("<p>x</p>"))], encryption=enc)
        with zipfile.ZipFile(epub) as zf:
            self.assertEqual(ex.encrypted_uris(zf), ["OEBPS/f.otf"])

    def test_no_encryption_file(self):
        epub = make_epub(self.tmp / "b.epub", [("c1.xhtml", xhtml("<p>x</p>"))])
        with zipfile.ZipFile(epub) as zf:
            self.assertEqual(ex.encrypted_uris(zf), [])

    def test_missing_rootfile_raises(self):
        p = self.tmp / "bad.epub"
        with zipfile.ZipFile(p, "w") as zf:
            zf.writestr("META-INF/container.xml", '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles/></container>')
        with self.assertRaises(ValueError) as cm:
            ex.extract_epub(p)
        self.assertIn("no rootfile", str(cm.exception))


class Images(TempDirCase):
    def test_extract_lists_images_and_write_images_dedupes_names(self):
        epub = make_epub(self.tmp / "b.epub", [("c1.xhtml", xhtml("<p>本文</p>"))],
                         images={"img/a.jpg": b"A1", "img2/a.jpg": b"A2", "empty.jpg": b""})
        _, _, images = ex.extract_epub(epub)
        self.assertEqual(sorted(images), ["OEBPS/empty.jpg", "OEBPS/img/a.jpg", "OEBPS/img2/a.jpg"])
        dest = self.tmp / "images"
        written = ex.write_images(epub, dest)
        names = sorted(p.name for p in written)
        self.assertEqual(names, ["a.jpg", "a_2.jpg"])           # empty image skipped, collision renamed
        self.assertEqual(sorted(p.read_bytes() for p in written), [b"A1", b"A2"])

    def test_write_images_does_not_overwrite_existing_files(self):
        epub = make_epub(self.tmp / "b.epub", [("c1.xhtml", xhtml("<p>x</p>"))], images={"a.jpg": b"NEW"})
        dest = self.tmp / "images"
        dest.mkdir()
        (dest / "a.jpg").write_bytes(b"OLD")
        ex.write_images(epub, dest)
        self.assertEqual((dest / "a.jpg").read_bytes(), b"OLD")
        self.assertEqual((dest / "a_2.jpg").read_bytes(), b"NEW")


class FileNames(unittest.TestCase):
    def test_filename_for(self):
        ch = ex.Chapter(3, "OEBPS/c3.xhtml", "第3章 嵐の夜", "x", False)
        self.assertEqual(ex.filename_for(ch, 3), "003_第3章_嵐の夜.txt")
        self.assertEqual(ex.filename_for(ex.Chapter(4, "h", "///", "x", False), 2), "04_ch_4.txt")
        self.assertEqual(ch.chars, 1)


if __name__ == "__main__":
    unittest.main()
