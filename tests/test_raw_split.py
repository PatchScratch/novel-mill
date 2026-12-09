"""Characterisation tests for wn-raw-split.py: heading detection modes, splitting, rules JSON."""
import json
import unittest

from helpers import TempDirCase, split_mod

sp = split_mod()


class SplitState(TempDirCase):
    """The module keeps USER_RULES / RULES_PATH / MAX_HEADING_LEN as globals: restore them."""

    def setUp(self):
        super().setUp()
        self._saved = (list(sp.USER_RULES), sp.RULES_PATH, sp.MAX_HEADING_LEN)
        self.addCleanup(self._restore)
        sp.USER_RULES = []

    def _restore(self):
        sp.USER_RULES, sp.RULES_PATH, sp.MAX_HEADING_LEN = self._saved


class HeadingOk(unittest.TestCase):
    def test_rules(self):
        self.assertTrue(sp.heading_ok("第一章 始まり"))
        self.assertFalse(sp.heading_ok(""))
        self.assertFalse(sp.heading_ok("   "))
        self.assertFalse(sp.heading_ok("「第一話」"))      # dialogue
        self.assertFalse(sp.heading_ok("（第一話）"))
        self.assertFalse(sp.heading_ok("x" * 81))          # too long
        self.assertTrue(sp.heading_ok("x" * 80))


class LinesOf(unittest.TestCase):
    def test_normalises_all_newline_styles(self):
        self.assertEqual(sp.lines_of("a\r\nb\rc\nd"), ["a", "b", "c", "d"])


class RegexModes(SplitState):
    def starts(self, mode, text):
        return sp.collect_starts(sp.lines_of(text), mode, "")

    def test_wa(self):
        text = "序\n第1話 出会い\n本文\n２話 次\n本文\n第三十话 完\n「第4話」\n"
        got = self.starts("wa", text)
        self.assertEqual([(i, t) for i, t in got],
                         [(1, "第1話 出会い"), (3, "２話 次"), (5, "第三十话 完")])

    def test_sho(self):
        text = "第2章 旅\nChapter 3\nChapter IV\nCh. 5\n제7장\nChapters are fun\n"
        got = [t for _, t in self.starts("sho", text)]
        self.assertEqual(got, ["第2章 旅", "Chapter 3", "Chapter IV", "Ch. 5", "제7장"])

    def test_ep_and_scene(self):
        self.assertEqual(self.starts("ep", "Episode 1\nep002\nEP.3 x\nbody\n"),
                         [(0, "Episode 1"), (1, "ep002"), (2, "EP.3 x")])
        self.assertEqual([t for _, t in self.starts("scene", "Scene 1\nシーン2\nscene_3\nx")],
                         ["Scene 1", "シーン2", "scene_3"])

    def test_named(self):
        text = "プロローグ\n本文\nエピローグ：終わり\nPrologue\nAfterword - Notes\nProlonged\n"
        got = [t for _, t in self.starts("named", text)]
        self.assertEqual(got, ["プロローグ", "エピローグ：終わり", "Prologue", "Afterword - Notes"])

    def test_volume(self):
        text = "第2巻\nVol. 3\nVolume 4 title\nBook 5\nArc 6\nvolcano\n"
        got = [t for _, t in self.starts("volume", text)]
        self.assertEqual(got, ["第2巻", "Vol. 3", "Volume 4 title", "Book 5", "Arc 6"])

    def test_ocr_page_tags(self):
        text = "[p001]\n本文\n  [p002]  \n[not a tag: x]\n"
        self.assertEqual(self.starts("ocr_page", text), [(0, "p001"), (2, "p002")])

    def test_pagebreak_titles_are_numbered(self):
        text = "a\n［＃改ページ］\nb\n[pagebreak]\nc\n<!-- pagebreak -->\n"
        self.assertEqual(self.starts("pagebreak", text), [(1, "page_1"), (3, "page_2"), (5, "page_3")])

    def test_rule_lines(self):
        text = "a\n⸻\nb\n* * *\nc\n---\nd\n___\n"
        got = [i for i, _ in self.starts("rule", text)]
        # '---' (ASCII hyphens) is not in the character class; '___' is
        self.assertEqual(got, [1, 3, 7])

    def test_custom_regex_searches_any_line_not_only_headings(self):
        got = sp.collect_starts(["abc", "xxSTARTxx", ""], "custom", "START")
        self.assertEqual(got, [(1, "xxSTARTxx")])

    def test_custom_bad_regex_raises_valueerror(self):
        with self.assertRaises(ValueError) as cm:
            sp.collect_starts(["a"], "custom", "(")
        self.assertIn("Bad regex", str(cm.exception))

    def test_unknown_mode_raises(self):
        with self.assertRaises(ValueError):
            sp.collect_starts(["a"], "nope", "")


class Aozora(SplitState):
    TEXT = (
        "［＃「第一部」は大見出し］\n"
        "第一部\n"
        "［＃「第一章」は中見出し］\n"
        "第一章\n"
        "本文\n"
        "［＃「第二部」は大見出し］\n"
        "本文\n"
        "［＃「終」は大見出し終わり］\n"
    )

    def test_start_markers_by_kind(self):
        lines = sp.lines_of(self.TEXT)
        self.assertEqual(sp.collect_aozora(lines, "大見出し"),
                         [(0, "第一部"), (5, "第二部"), (7, "終")])
        self.assertEqual(sp.collect_aozora(lines, "中見出し"), [(2, "第一章")])
        self.assertEqual(sp.collect_aozora(lines, "小見出し"), [])

    def test_end_marker_prefers_previous_line_when_it_holds_the_title(self):
        lines = ["本文", "終章", "［＃「終章」は大見出し終わり］", "次"]
        self.assertEqual(sp.collect_aozora(lines, "大見出し"), [(1, "終章")])


class ApplySplits(SplitState):
    def test_empty_starts(self):
        self.assertEqual(sp.apply_splits(["a"], []), [])

    def test_preamble_becomes_front_matter(self):
        lines = ["題名", "著者", "第1話", "本文1", "第2話", "本文2"]
        parts = sp.apply_splits(lines, [(2, "第1話"), (4, "第2話")])
        self.assertEqual([(p.index, p.start_line, p.title) for p in parts],
                         [(0, 1, "front_matter"), (1, 3, "第1話"), (2, 5, "第2話")])
        self.assertEqual(parts[0].body, "題名\n著者\n")
        self.assertEqual(parts[1].body, "第1話\n本文1\n")
        self.assertEqual(parts[2].body, "第2話\n本文2\n")

    def test_no_preamble_no_front_matter(self):
        parts = sp.apply_splits(["第1話", "a"], [(0, "第1話")])
        self.assertEqual([p.index for p in parts], [1])

    def test_duplicate_starts_and_order_are_cleaned(self):
        parts = sp.apply_splits(["h1", "a", "h2", "b"], [(2, "h2"), (0, "h1"), (0, "dup")])
        self.assertEqual([p.title for p in parts], ["h1", "h2"])

    def test_chars_property_counts_body_with_newline(self):
        parts = sp.apply_splits(["h", "abc"], [(0, "h")])
        self.assertEqual(parts[0].chars, len("h\nabc\n"))


class FileNames(unittest.TestCase):
    def test_filename_for(self):
        front = sp.Split(0, 1, "front_matter", "x")
        ch = sp.Split(7, 10, "第7話 旅立ち", "x")
        self.assertEqual(sp.filename_for(front, 3), "000_front.txt")
        self.assertEqual(sp.filename_for(ch, 3), "007_第7話_旅立ち.txt")
        self.assertEqual(sp.filename_for(sp.Split(12, 1, "???", "x"), 2), "12_part_12.txt")


class AutoPick(SplitState):
    def test_picks_the_family_with_most_hits(self):
        text = "\n".join(["第1話", "a", "第2話", "b", "第3話", "c"])
        self.assertEqual(sp.pick_auto(sp.lines_of(text)), "generic")  # generic outweighs by 1.05

    def test_ocr_tags_are_weighted_triple(self):
        text = "\n".join(["[p1]", "a", "[p2]", "b", "第1話", "第2話"])
        self.assertEqual(sp.pick_auto(sp.lines_of(text)), "ocr_page")

    def test_nothing_found_falls_back_to_generic(self):
        self.assertEqual(sp.pick_auto(["plain", "text"]), "generic")

    def test_single_rule_or_pagebreak_scores_zero(self):
        self.assertEqual(sp.score_mode(["a", "⸻", "b"], "rule"), 0)
        self.assertEqual(sp.score_mode(["a", "⸻", "b", "⸻"], "rule"), 2)
        self.assertEqual(sp.score_mode(["a"], "auto"), 0)
        self.assertEqual(sp.score_mode(["a"], "custom"), 0)


class StripMarkup(unittest.TestCase):
    def test_strips_aozora_ruby_and_pagebreaks(self):
        text = "［＃「第一話」は大見出し］\n第一話\n漢字《かんじ》\n［＃改ページ］\n本文［＃ここから］\n"
        self.assertEqual(sp.strip_markup(text), "第一話\n漢字\n\n本文\n")

    def test_html_tags_leave_a_stray_gt_SUSPECTED_BUG(self):
        # strip_markup uses re.sub(r"<[^>]+", ...) (no closing '>'), so every tag
        # leaves its '>' behind. Pinned as-is; a fix would turn this into "a x c\n".
        self.assertEqual(sp.strip_markup("a <b>x</b> c\n"), "a >x> c\n")


class UserRules(SplitState):
    def test_bundled_rules_file_loads(self):
        msg = sp.load_user_rules(sp.SCRIPT_DIR / "wn-raw-split.rules.json")
        self.assertTrue(msg.startswith("Loaded 3 user rules from wn-raw-split.rules.json (2 enabled)"), msg)
        self.assertEqual([r.id for r in sp.USER_RULES], ["part_en", "day_n", "html_chapter"])

    def test_missing_file_clears_rules(self):
        sp.USER_RULES = [sp.UserRule("x", "x", "x")]
        msg = sp.load_user_rules(self.tmp / "missing.json")
        self.assertIn("No rules file at", msg)
        self.assertEqual(sp.USER_RULES, [])

    def test_load_applies_heading_max_len_and_skips_incomplete_rules(self):
        p = self.write("r.json", json.dumps({
            "heading_max_len": 120,
            "rules": [
                {"id": "a", "pattern": "^A"},
                {"id": "", "pattern": "^B"},
                {"id": "c", "pattern": ""},
            ],
        }))
        sp.load_user_rules(p)
        self.assertEqual(sp.MAX_HEADING_LEN, 120)
        self.assertEqual([r.id for r in sp.USER_RULES], ["a"])
        r = sp.USER_RULES[0]
        self.assertTrue(r.enabled and r.in_auto and r.in_generic and r.whole_line)
        self.assertEqual((r.weight, r.flags, r.label), (1.0, "", "a"))

    def test_tiny_heading_max_len_is_ignored(self):
        p = self.write("r.json", json.dumps({"heading_max_len": 5, "rules": []}))
        before = sp.MAX_HEADING_LEN
        sp.load_user_rules(p)
        self.assertEqual(sp.MAX_HEADING_LEN, before)

    def test_bad_regex_raises_with_rule_id(self):
        p = self.write("r.json", json.dumps({"rules": [{"id": "bad", "pattern": "("}]}))
        with self.assertRaises(ValueError) as cm:
            sp.load_user_rules(p)
        self.assertIn("Rule bad", str(cm.exception))

    def test_save_roundtrip(self):
        sp.USER_RULES = [sp.UserRule("a", "Alpha", "^A", flags="i", weight=2.5)]
        dest = self.tmp / "out.json"
        sp.save_user_rules(dest)
        data = json.loads(dest.read_text(encoding="utf-8"))
        self.assertEqual(data["rules"][0]["id"], "a")
        self.assertEqual(data["rules"][0]["weight"], 2.5)
        sp.USER_RULES = []
        sp.load_user_rules(dest)
        self.assertEqual(sp.USER_RULES[0].label, "Alpha")

    def test_flags_compile(self):
        r = sp.UserRule("a", "a", "^abc$", flags="im")
        import re
        self.assertTrue(r.compile().flags & re.IGNORECASE)
        self.assertTrue(r.compile().flags & re.MULTILINE)

    def test_user_rule_modes_and_enabled_gate(self):
        sp.USER_RULES = [
            sp.UserRule("day", "Day", r"^Day\s*\d+", flags="i"),
            sp.UserRule("off", "Off", r"^Off", enabled=False),
        ]
        lines = ["Day 1", "x", "day 2", "Off 1"]
        self.assertEqual([i for i, _ in sp.collect_starts(lines, "day", "")], [0, 2])
        self.assertEqual(sp.collect_starts(lines, "off", ""), [])
        self.assertEqual([m for m, _ in sp.all_modes()][-1], "day")  # disabled rule not offered
        self.assertIn(("day", "User: Day"), sp.all_modes())

    def test_whole_line_false_searches_inside_line(self):
        rule = sp.UserRule("x", "x", "MARK", whole_line=False)
        got = sp.collect_user_rule(["aaa MARK bbb", "none"], rule)
        self.assertEqual(got, [(0, "aaa MARK bbb")])
        rule2 = sp.UserRule("x", "x", "MARK", whole_line=True)
        self.assertEqual(sp.collect_user_rule(["aaa MARK bbb"], rule2), [(0, "aaa MARK bbb")])
        self.assertEqual(sp.collect_user_rule(["「MARK」"], rule2), [])  # dialogue is not a heading

    def test_generic_includes_user_rules_flagged_in_generic(self):
        sp.USER_RULES = [sp.UserRule("p", "p", r"^Part\s+\d+", in_generic=True)]
        got = sp.collect_generic(["Part 1", "text", "第2話"])
        self.assertEqual(got, [(0, "Part 1"), (2, "第2話")])


class EndToEnd(SplitState):
    def test_split_a_small_book(self):
        raw = ("前書き文\n"
               "第1話 出会い\n" + "あ" * 10 + "\n"
               "第2話 別れ\n" + "い" * 10 + "\n")
        lines = sp.lines_of(raw)
        mode = sp.pick_auto(lines)
        parts = sp.apply_splits(lines, sp.collect_starts(lines, mode, ""))
        names = [sp.filename_for(p, 3) for p in parts]
        self.assertEqual(names, ["000_front.txt", "001_第1話_出会い.txt", "002_第2話_別れ.txt"])


if __name__ == "__main__":
    unittest.main()
