"""Tests for `alien-review --check`: the grammar of an alien review's records.

Each test writes a set of records to a temporary folder, as `alien-review` lays them out,
and checks the flags `check.check()` returns. The grammar is the briefs'.
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "alien-review", "scripts"))
from alien_review import check  # noqa: E402

HEAD = "0123456789abcdef0123456789abcdef01234567"

ASTRA = """\
# Alien review: PR #1 @ 0123456, {step}, finder: Astra

## Findings
### A1. The export drops a file
- Where: scripts/alien-review:10
- Scores: S3 L3 D3 = 27, fixed
- Likelihood: every run
- Issue: it drops it
- Fix: keep it

### A2. A typo
- Where: README.md:1
- Scores: S1 L1 D1 = 1, caveat
- Likelihood: always
- Issue: a typo
- Fix: fix it

## Not checked
REVIEW COMPLETE x
"""

GEMINI = """\
# Alien review: PR #1 @ 0123456, {step}, finder: Gemini

## Findings
### G1. The export loses a file
- Where: scripts/alien-review:10
- Scores: S3 L3 D3 = 27, fixed
- Likelihood: every run
- Issue: same as A1
- Fix: keep it

## Not checked
REVIEW COMPLETE y
"""

FABLE = """\
# Alien review: PR #1 @ 0123456, {step}, referee: Fable

- **A1. UPHELD.** S3 L3 D3 = 27, fixed. The export uses git archive, which honours export-ignore.
  Solution: export with git ls-tree and git cat-file.
- **A2. UPHELD.** S1 L1 D1 = 1, caveat. Cosmetic.
- **G1. DUPLICATE of A1.** The same file, the same cause.
"""


def last(verdict, head=HEAD, body=""):
    return f"""\
# Alien review: PR #1 @ 0123456, last say: Astra

{body}
## Verdict
{verdict}
head {head}
"""


def request(step, commit=HEAD):
    return f"""\
<!-- alien-review
mode: {"plan" if step == "PLAN-2" else "build"}
step: {step}
pass: last
reviewer: astra
commit: {commit}
find: {step}-astra-find.md
find: {step}-gemini-find.md
rule: {step}-fable-rule.md
-->
# Alien review, the last say
"""


class CheckTest(unittest.TestCase):
    def records(self, step="BUILD-5", fable=FABLE, last_say=None, req=None, astra=ASTRA, gemini=GEMINI):
        d = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(d))
        files = {
            f"{step}-astra-find.md": astra.format(step=step),
            f"{step}-gemini-find.md": gemini.format(step=step),
            f"{step}-fable-rule.md": fable.format(step=step),
            f"{step}-astra-last.md": last_say if last_say is not None else last("GOTO BUILD-1"),
            f"{step}-astra-last-request.md": req if req is not None else request(step),
        }
        for name, text in files.items():
            with open(os.path.join(d, name), "w") as f:
                f.write(text)
        return check.check(os.path.join(d, f"{step}-astra-last.md"))

    def assertFlag(self, flags, part):
        self.assertTrue(any(part in f for f in flags), f"no flag containing {part!r} in {flags}")

    # A well-formed set passes.

    def test_build_back_to_build_1_over_a_fixed_finding_passes(self):
        self.assertEqual(self.records(), [])

    def test_a_ruling_carried_forward_and_a_duplicate_of_an_a_id_pass(self):
        flags = self.records(last_say=last("GOTO BUILD-1", body="No change to the rulings.\n"))
        self.assertEqual(flags, [])

    def test_an_overturn_that_dismisses_the_fixed_finding_lets_build_go_to_ship(self):
        body = "- **A1. DISMISSED.** The export already uses ls-tree.\n"
        self.assertEqual(self.records(last_say=last("GOTO SHIP-1", body=body)), [])

    def test_a_rejected_solution_with_its_replacement_passes(self):
        body = "- **A1.**\n  Solution: export with git ls-tree -z, and check each blob's size.\n"
        self.assertEqual(self.records(last_say=last("GOTO BUILD-1", body=body)), [])

    def test_open_with_goto_plan_1_passes(self):
        body = "- **A1.**\n  OPEN: no export keeps symlinks and reads attributes both.\n"
        self.assertEqual(self.records(last_say=last("GOTO PLAN-1", body=body)), [])

    # PLAN-2: Fable's solutions are applied before the last say.

    def test_plan_goes_to_plan_3_over_a_fixed_finding_whose_solution_stands(self):
        self.assertEqual(self.records("PLAN-2", last_say=last("GOTO PLAN-3")), [])

    def test_plan_to_plan_3_is_flagged_once_that_solution_is_rejected(self):
        body = "- **A1.**\n  Solution: a different export.\n"
        flags = self.records("PLAN-2", last_say=last("GOTO PLAN-3", body=body))
        self.assertFlag(flags, "A1")
        self.assertFlag(flags, "forward")

    def test_plan_to_plan_3_is_flagged_over_a_finding_the_last_say_raised_to_a_blocker(self):
        body = "- **A2. UPHELD.** S5 L2 D3 = 30, blocker. It reaches the owner's login.\n  Solution: drop it.\n"
        flags = self.records("PLAN-2", last_say=last("GOTO PLAN-3", body=body))
        self.assertFlag(flags, "A2")

    # Flags.

    def test_a_finding_with_no_final_ruling_is_flagged(self):
        fable = FABLE.replace("- **A2. UPHELD.** S1 L1 D1 = 1, caveat. Cosmetic.\n", "")
        self.assertFlag(self.records(fable=fable), "A2: no ruling")

    def test_a_line_outside_the_grammar_is_flagged(self):
        fable = FABLE + "- **A3 UPHELD** S1 L1 D1 = 1 caveat.\n"
        self.assertFlag(self.records(fable=fable), "outside the grammar")

    def test_a_no_findings_ruling_with_bullet_notes_passes(self):
        astra = ASTRA.split("## Findings")[0] + "## Findings\nNone.\n\n## Not checked\nREVIEW COMPLETE x\n"
        gemini = GEMINI.split("## Findings")[0] + "## Findings\nNone.\n\n## Not checked\nREVIEW COMPLETE y\n"
        fable = ("# Alien review: PR #1 @ 0123456, {step}, referee: Fable\n\n"
                 "Neither finder made a finding, so there is nothing to rule on.\n\n"
                 "- **Checked:** the diff against the ticket's criteria.\n"
                 "- **Read:** `tree/AGENTS.md` and `tree/.agents/principles.md`.\n"
                 "- **Re-checked AC2:** the cycle log.\n")
        flags = self.records(astra=astra, gemini=gemini, fable=fable, last_say=last("GOTO SHIP-1"))
        self.assertEqual(flags, [])

    def test_a_malformed_ruling_beside_notes_in_a_rule_record_is_flagged(self):
        malformed = ["- **A2 DISMISSED** No reason.", "- **a2. UPHELD.** S1 L1 D1 = 1, caveat.",
                     "- **AA2. UPHELD.** S5 L2 D3 = 30, blocker.", "- **A-2. UPHELD.** S5 L2 D3 = 30, blocker.",
                     "- **A2DISMISSED.** Run together.",
                     "- **Checked:** A2's fix."]  # a note's label, but it names an id, so it is a ruling
        flags = self.records(fable=FABLE + "- **Checked:** the export.\n" + "".join(m + "\n" for m in malformed))
        for m in malformed:
            self.assertFlag(flags, f"outside the grammar: {m}")
        self.assertFalse(any("the export" in f for f in flags), flags)

    def test_a_last_say_with_a_malformed_id_is_flagged(self):
        body = "- **a2. UPHELD.** S5 L2 D3 = 30, blocker.\n"
        self.assertFlag(self.records(last_say=last("GOTO BUILD-1", body=body)), "the last say: a line outside the grammar")

    def test_a_note_bullet_in_the_last_say_is_still_flagged(self):
        body = "- **Checked:** the rulings.\n"
        self.assertFlag(self.records(last_say=last("GOTO BUILD-1", body=body)), "the last say: a line outside the grammar")

    def test_a_ruling_for_an_id_no_finder_made_is_flagged(self):
        fable = FABLE + "- **A9. DISMISSED.** Nothing.\n"
        self.assertFlag(self.records(fable=fable), "A9")

    def test_an_upheld_fixed_finding_with_no_solution_or_open_is_flagged(self):
        fable = FABLE.replace("  Solution: export with git ls-tree and git cat-file.\n", "")
        self.assertFlag(self.records(fable=fable), "A1: upheld fixed with no Solution: or OPEN:")

    def test_open_with_any_verdict_but_plan_1_is_flagged(self):
        body = "- **A1.**\n  OPEN: unresolved.\n"
        self.assertFlag(self.records(last_say=last("GOTO BUILD-1", body=body)), "OPEN")

    def test_a_last_say_with_no_goto_is_flagged(self):
        say = last("GOTO BUILD-1").replace("GOTO BUILD-1\n", "")
        self.assertFlag(self.records(last_say=say), "no GOTO")

    def test_a_goto_the_step_does_not_allow_is_flagged(self):
        self.assertFlag(self.records(last_say=last("GOTO PLAN-3")), "not allowed at BUILD-5")

    def test_a_missing_head_is_flagged(self):
        say = last("GOTO BUILD-1").replace(f"head {HEAD}\n", "")
        self.assertFlag(self.records(last_say=say), "no head")

    def test_a_head_that_is_not_the_requests_commit_is_flagged(self):
        flags = self.records(last_say=last("GOTO BUILD-1", head="f" * 40))
        self.assertFlag(flags, "not the request's commit")

    def test_a_goto_forward_over_a_standing_fixed_finding_is_flagged(self):
        self.assertFlag(self.records(last_say=last("GOTO SHIP-1")), "forward")

    def test_a_disposition_its_scores_do_not_give_is_flagged(self):
        fable = FABLE.replace("S1 L1 D1 = 1, caveat", "S5 L2 D1 = 10, caveat")
        self.assertFlag(self.records(fable=fable), "A2: S5 L2 is a blocker")

    def test_a_caveat_scored_27_or_more_is_flagged(self):
        fable = FABLE.replace("S1 L1 D1 = 1, caveat", "S3 L3 D3 = 27, caveat")
        self.assertFlag(self.records(fable=fable), "A2: 27 or more is fixed")

    def test_a_fixed_finding_scored_under_27_is_flagged(self):
        fable = FABLE.replace("S1 L1 D1 = 1, caveat", "S2 L3 D4 = 24, fixed")
        self.assertFlag(self.records(fable=fable), "A2: under 27 is a caveat, not fixed (24)")

    def test_fixed_at_27_and_a_blocker_under_27_are_not_flagged_as_under_27(self):
        # The last is a blocker classed fixed: it is told it is a blocker, not that it is a caveat.
        for scores in ("S3 L3 D3 = 27, fixed", "S5 L2 D1 = 10, blocker", "S5 L2 D1 = 10, fixed"):
            flags = self.records(fable=FABLE.replace("S1 L1 D1 = 1, caveat", scores))
            self.assertFalse(any("under 27" in f for f in flags), flags)
        self.assertFlag(flags, "A2: S5 L2 is a blocker, not fixed")

    def test_the_class_is_judged_on_the_product_not_the_typed_score(self):
        for typed, said in (("S3 L3 D3 = 9, fixed", "9 is not 3 x 3 x 3"), ("S1 L1 D1 = 27, caveat", "27 is not 1 x 1 x 1")):
            flags = self.records(fable=FABLE.replace("S1 L1 D1 = 1, caveat", typed))
            self.assertFlag(flags, f"A2: {said}")
            self.assertFalse(any("under 27" in f or "27 or more" in f for f in flags), flags)

    def test_a_blocker_classed_caveat_is_told_only_that_it_is_a_blocker(self):
        flags = self.records(fable=FABLE.replace("S1 L1 D1 = 1, caveat", "S5 L2 D3 = 30, caveat"))
        self.assertFlag(flags, "A2: S5 L2 is a blocker, not caveat")
        self.assertFalse(any("27 or more" in f for f in flags), flags)

    def test_a_score_that_is_not_the_product_is_flagged(self):
        fable = FABLE.replace("S1 L1 D1 = 1, caveat", "S1 L1 D2 = 1, caveat")
        self.assertFlag(self.records(fable=fable), "A2: 1 is not 1 x 1 x 2")

    def test_a_duplicate_of_an_unknown_id_is_flagged(self):
        fable = FABLE.replace("DUPLICATE of A1", "DUPLICATE of A7")
        self.assertFlag(self.records(fable=fable), "G1: a duplicate of A7")

    def test_a_record_the_request_names_but_is_missing_is_flagged(self):
        req = request("BUILD-5").replace("rule: BUILD-5-fable-rule.md", "rule: BUILD-5-fable-rule-retry-9.md")
        self.assertFlag(self.records(req=req), "missing")


    def test_a_request_that_names_one_finder_only_is_flagged(self):
        req = request("BUILD-5").replace("find: BUILD-5-gemini-find.md\n", "")
        self.assertFlag(self.records(req=req), "one Astra list, one Gemini list and one ruling")

    def test_a_retry_named_set_passes(self):
        req = request("BUILD-5").replace("find: BUILD-5-gemini-find.md", "find: BUILD-5-gemini-find-retry-1.md")
        d = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(d))
        for name, text in {"BUILD-5-astra-find.md": ASTRA.format(step="BUILD-5"),
                           "BUILD-5-gemini-find-retry-1.md": GEMINI.format(step="BUILD-5"),
                           "BUILD-5-fable-rule.md": FABLE.format(step="BUILD-5"),
                           "BUILD-5-astra-last.md": last("GOTO BUILD-1"),
                           "BUILD-5-astra-last-request.md": req}.items():
            with open(os.path.join(d, name), "w") as f:
                f.write(text)
        self.assertEqual(check.check(os.path.join(d, "BUILD-5-astra-last.md")), [])

    def test_a_request_that_is_not_the_last_say_is_flagged(self):
        req = request("BUILD-5").replace("pass: last", "pass: find")
        self.assertFlag(self.records(req=req), "not the last say's")

    def test_a_record_name_outside_the_folder_or_another_step_is_flagged(self):
        for name in ("../BUILD-5-fable-rule.md", "PLAN-2-fable-rule.md"):
            req = request("BUILD-5").replace("rule: BUILD-5-fable-rule.md", f"rule: {name}")
            self.assertFlag(self.records(req=req), "not a record of this step")

    def test_a_flag_holds_no_terminal_control_character(self):
        fable = FABLE + "- **A3 UPHELD** \x1b]0;planted\x07 S1.\n"
        flags = self.records(fable=fable)
        self.assertTrue(flags and all("\x1b" not in f and "\x07" not in f for f in flags), flags)


if __name__ == "__main__":
    unittest.main()
