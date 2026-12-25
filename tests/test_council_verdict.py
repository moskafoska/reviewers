"""Tests for `council-verdict`."""
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "skills", "council-review", "scripts"))
import verdict  # noqa: E402


class CouncilVerdictTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)

    def write(self, name, text):
        path = os.path.join(self.dir, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def write_all_clear(self):
        for g in verdict.GROUNDS:
            self.write(f"{g}-ruling.md", f"Ground: {g}\nNo findings.\n")

    def test_caveat_blocker_and_removes_only_fixtures(self):
        self.write_all_clear()
        # Caveat: S=2 L=2 D=2 => 8 (<27, not blocker) -> 1
        self.write("effective-ruling.md", "Ground: effective\n- E1: UPHELD S=2 L=2 D=2 minor edge note\n")
        # Blocker: S=5 L=2 D=1 => 10, but S=5 & L>=2 is a blocker -> 2
        self.write("secure-ruling.md", "Ground: secure\n- S1: UPHELD S=5 L=2 D=1 auth bypass\n")
        # A removal with no reference: scored by its S*L*D -> 1
        self.write("minimal-ruling.md", "Ground: minimal\n- M1: UPHELD S=1 L=1 D=1 removes_only refs=0 dead helper\n")
        # Dismissed item leaves cell at 0
        self.write("human-first-ruling.md", "Ground: human-first\n- H1: DISMISSED style preference\n")

        first = verdict.score_files(verdict.collect_paths([self.dir]))
        second = verdict.score_files(verdict.collect_paths([self.dir]))
        self.assertEqual([1, 2, 0, 1, 0], first)
        self.assertEqual(first, second)
        self.assertEqual("[1,2,0,1,0]", verdict.format_verdict(first))

    def test_missing_ground_is_refused(self):
        for g in verdict.GROUNDS[:-1]:  # omit 'efficient'
            self.write(f"{g}-ruling.md", f"Ground: {g}\nNo findings.\n")
        with self.assertRaisesRegex(verdict.VerdictError, "missing ground.*efficient"):
            verdict.score_files(verdict.collect_paths([self.dir]))

    def test_upheld_without_sld_scores_is_refused(self):
        self.write_all_clear()
        self.write("effective-ruling.md", "Ground: effective\n- E1: UPHELD missing score\n")
        with self.assertRaisesRegex(verdict.VerdictError, "missing valid S/L/D"):
            verdict.score_files(verdict.collect_paths([self.dir]))

    def test_shipped_ruling_template_em_dash_and_bold_scores_blocker(self):
        self.write_all_clear()
        self.write(
            "effective-ruling.md",
            "# Effective ruling — referee\n\n> Commit: abc1234\n\n"
            "- **E1 — UPHELD** — S=5 L=2 D=1 — fail-open check — `scripts/foo.py:10`\n"
            "- **E2 — DISMISSED** — not an issue — `scripts/foo.py:20`\n",
        )
        self.assertEqual([2, 0, 0, 0, 0], verdict.score_files(verdict.collect_paths([self.dir])))

    def test_unparsed_ruling_file_fails_closed(self):
        self.write_all_clear()
        self.write("secure-ruling.md", "# Secure ruling\n\nEverything looks totally fine!\n")
        with self.assertRaisesRegex(verdict.VerdictError, "no recognised ruling item"):
            verdict.score_files(verdict.collect_paths([self.dir]))

    def test_clean_light_council_scores_all_zeros(self):
        self.write("light-ruling.md", "# Light ruling\n\nNo findings.\n")
        self.assertEqual([0, 0, 0, 0, 0], verdict.score_files(verdict.collect_paths([self.dir])))

    def test_a_light_ruling_with_one_item_covers_all_five_grounds(self):
        self.write("light-ruling.md", "# Light ruling\n\n- **E1 — UPHELD** — S=2 L=2 D=2 — a wrong fact — `README.md:3`\n")
        self.assertEqual([1, 0, 0, 0, 0], verdict.score_dir(self.dir, prose_only=True))
        # Only for a change that is prose only; and never beside a full council's files.
        with self.assertRaisesRegex(verdict.VerdictError, "not prose only"):
            verdict.score_dir(self.dir, prose_only=False)
        self.write("secure-s1-review.md", "No findings.\n")
        with self.assertRaisesRegex(verdict.VerdictError, "a full council's files too"):
            verdict.score_dir(self.dir, prose_only=True)

    def test_a_finding_written_out_of_form_is_refused_not_skipped(self):
        self.write_all_clear()
        self.write("secure-ruling.md", "Ground: secure\n- S1: DISMISSED fine\n- **S2 - UPHOLD** S=5 L=5 D=5 a hole\n")
        with self.assertRaisesRegex(verdict.VerdictError, "not UPHELD or DISMISSED"):
            verdict.score_dir(self.dir)

    def test_a_folder_is_held_to_its_slices_and_to_its_reviews_items(self):
        for g in ("effective", "human-first"):
            self.write(f"{g}-review.md", "No findings.\n")
        for g in ("secure", "minimal", "efficient"):
            self.write(f"{g}-s1-review.md", "No findings.\n")
        self.assertEqual([0, 0, 0, 0, 0], verdict.score_dir(self.dir))

        # A second slice that only one ground reviewed: the other two did not finish.
        self.write("secure-s2-review.md", "No findings.\n")
        with self.assertRaisesRegex(verdict.VerdictError, r"minimal: slice\(s\) \[2\]"):
            verdict.score_dir(self.dir)
        for g in ("minimal", "efficient"):
            self.write(f"{g}-s2-review.md", "No findings.\n")
        self.assertEqual([0, 0, 0, 0, 0], verdict.score_dir(self.dir))

        # Both slices are there, and the change's commits make three: the last was dropped by all.
        with self.assertRaisesRegex(verdict.VerdictError, r"reviewed 2 slice\(s\), and the change has 3"):
            verdict.score_dir(self.dir, slices=3)
        self.assertEqual([0, 0, 0, 0, 0], verdict.score_dir(self.dir, slices=2))

        # A stale review beside a current ruling is still another commit's, though only the ruling scores.
        self.write("human-first-review.md", "# Review\n\n> Ground: human-first · Commit: bbbbbbb · Created: x\n\n### H1. [severity: low] one\n")
        self.write("human-first-ruling.md", "# Ruling\n\n> Commit: aaaaaaa\n\n- **H1 — DISMISSED** — fine — `a.rb:1`\n")
        with self.assertRaisesRegex(verdict.VerdictError, "human-first-review.md: its Commit: is not"):
            verdict.score_dir(self.dir, commit="a" * 40)
        self.write("human-first-review.md", "# Review\n\n> Ground: human-first · Commit: aaaaaaa · Created: x\n\n### H1. [severity: low] one\n")
        self.assertEqual([0, 0, 0, 0, 0], verdict.score_dir(self.dir, commit="a" * 40))

        # A review raised two items and its ruling ruled one.
        self.write("effective-review.md", "# Effective review\n\n## Findings\n\n### E1. [severity: high] one\n\n### E2. [severity: high] two\n")
        self.write("effective-ruling.md", "- **E1 — DISMISSED** — fine — `a.rb:1`\n")
        with self.assertRaisesRegex(verdict.VerdictError, "no ruling on E2"):
            verdict.score_dir(self.dir)

    def test_ambiguous_evidence_is_refused(self):
        for text in ["- H1: DISMISSED wrong ground", "- E1: UPHELD S=1 S=5 L=2 D=1",
                     "- E1: UPHELD S=1 L=2 D=1 S=5", "- E1: DISMISSED\n- E1: DISMISSED"]:
            with self.subTest(text=text), self.assertRaises(verdict.VerdictError):
                verdict.parse_text(text, "effective-ruling.md")
        for path in ["secure-s2-ruling.md", "minimal-s1-ruling.md"]:
            with self.assertRaises(verdict.VerdictError):
                verdict.parse_text("- S1.1: DISMISSED", path)
        self.write("light-review.md", "### E1. bad\nNo findings.\n")
        with self.assertRaises(verdict.VerdictError):
            verdict.score_dir(self.dir)

    def test_a_reason_that_says_removes_is_not_the_marker(self):
        _, cells = verdict.parse_text("- E1: UPHELD S=1 L=1 D=1 — only removes a symptom", "effective-ruling.md")
        self.assertEqual(1, cells["effective"])

    def cell(self, line, name="minimal-ruling.md"):
        return verdict.parse_text(line, name)[1][verdict.infer_ground_from_name(name)]

    def test_a_removal_is_scored_by_its_sld_whatever_its_refs(self):
        self.assertEqual(1, self.cell("- M1: UPHELD S=1 L=1 D=1 removes_only refs=0 blank line"))
        self.assertEqual(1, self.cell("- M1: UPHELD S=2 L=3 D=4 removes_only refs=3 inline wrapper"))
        self.assertEqual(2, self.cell("- M1: UPHELD S=3 L=3 D=3 removes_only refs=0 dead branch"))
        self.assertEqual(2, self.cell("- M1: UPHELD S=3 L=3 D=3 removes_only refs=12 dead branch"))
        self.assertEqual(2, self.cell("- M1: UPHELD S=5 L=2 D=1 removes_only refs=0 dead check"))

    def test_the_threshold_is_27_with_or_without_the_marker(self):
        # 25 is the highest product under 27 that is not a blocker's; 26 is no product of 1..5.
        self.assertEqual(1, self.cell("- M1: UPHELD S=1 L=5 D=5 removes_only refs=3 inline wrapper"))
        self.assertEqual(1, self.cell("- M1: UPHELD S=1 L=5 D=5 a slow path"))
        self.assertEqual(2, self.cell("- M1: UPHELD S=3 L=3 D=3 a slow path"))

    def test_the_template_form_and_capitals_carry_the_count(self):
        self.assertEqual(1, self.cell("- **M1 — UPHELD** — S=1 L=1 D=1 removes_only refs=0 — blank line — `a.py:12`"))
        self.assertEqual(1, self.cell("- M1: UPHELD S=1 L=1 D=1 REMOVES_ONLY REFS=0 blank line"))

    def test_a_removal_without_its_count_is_refused(self):
        for tail in ("removes_only dead helper", "removes_only — dead helper", "removes_only"):
            with self.assertRaisesRegex(verdict.VerdictError, r"minimal-ruling\.md:1: .*M1.*removes_only without refs=<n>"):
                self.cell(f"- M1: UPHELD S=1 L=1 D=1 {tail}")

    def test_a_count_out_of_form_is_refused_as_that(self):
        for tail in (
            "removes_only refs=03 x", "removes_only refs=-1 x", "removes_only refs=5abc", "removes_only refs=x",
            "removes_only refs= x", "removes_only refs=3.5 x", "removes_only refs=3-x", "removes_only: refs=3 x",
        ):
            with self.assertRaisesRegex(verdict.VerdictError, r"minimal-ruling\.md:1: .*M1.*the count is not in form", msg=tail):
                self.cell(f"- M1: UPHELD S=1 L=1 D=1 {tail}")

    def test_a_count_may_close_the_bold(self):
        self.assertEqual(1, self.cell("- **M1 — UPHELD — S=1 L=1 D=1 removes_only refs=0** — blank line"))

    def test_a_count_out_of_form_or_out_of_place_is_refused(self):
        for tail in (
            "refs=0 no marker", "removes_only refs=0 — callers, refs=2 more", "— not removes_only, it adds a line",
        ):
            with self.assertRaises(verdict.VerdictError, msg=tail):
                self.cell(f"- M1: UPHELD S=1 L=1 D=1 {tail}")

    def test_the_marker_is_written_bare_straight_after_the_scores(self):
        for tail in (
            "[removes_only refs=0] x", "(removes_only refs=0) x", "`removes_only refs=0` x",
            "**removes_only refs=0** x", "— removes_only refs=0 — x", "removes_only refs=0 — see refs: tests",
        ):
            with self.assertRaises(verdict.VerdictError, msg=tail):
                self.cell(f"- M1: UPHELD S=1 L=1 D=1 {tail}")

    def test_a_dismissed_reason_may_name_the_marker(self):
        self.assertEqual(0, self.cell("- M1: DISMISSED it adds a line, so it is not removes_only, refs=2"))

    def test_a_light_ruling_carries_the_count_too(self):
        self.assertEqual(1, verdict.parse_text("- M1: UPHELD S=1 L=1 D=1 removes_only refs=0 x", "light-ruling.md")[1]["minimal"])

    def test_sparse_and_noncanonical_slice_names_are_refused(self):
        with self.assertRaises(verdict.VerdictError):
            verdict.check_slices(["secure-s1000000000-review.md"])
        self.write("secure-s1-REVIEW.md", "No findings.")
        with self.assertRaisesRegex(verdict.VerdictError, "noncanonical"):
            verdict.score_dir(self.dir)

    def test_verdict_txt_states_the_vector_and_the_commit(self):
        self.write("verdict.txt", "[0,1,0,0,0]\ncommit " + "a" * 40 + "\n")
        self.assertEqual((("[0,1,0,0,0]", "a" * 40), False), verdict.read_stated(self.dir))
        self.write("verdict.txt", "[0,1,0,0,0]\ncommit " + "a" * 40 + "\nfocused\n")
        self.assertEqual((("[0,1,0,0,0]", "a" * 40), True), verdict.read_stated(self.dir))
        self.write("verdict.txt", "[0,1,0,0,0] abc1234\n")
        with self.assertRaisesRegex(verdict.VerdictError, "commit <full sha>"):
            verdict.read_stated(self.dir)


if __name__ == "__main__":
    unittest.main()
