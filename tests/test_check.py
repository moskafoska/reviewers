"""Tests for `alien-review --check`: the grammar of an alien review's records.

Each test writes a set of records to a temporary folder, as `alien-review` lays them out,
and checks the flags `check.check()` returns. The grammar is the briefs'. The set is a review of a
change Anthropic's model wrote: Astra and Gemini find, Gemini rules, Astra has the last say.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "alien-review", "scripts")
sys.path.insert(0, SCRIPTS)
from alien_review import check, lineup, merge  # noqa: E402

HEAD = "0123456789abcdef0123456789abcdef01234567"
BASE = "b" * 40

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

RULING = """\
# Alien review: PR #1 @ 0123456, {step}, referee

- **N1. UPHELD.** S3 L3 D3 = 27, fixed. The export uses git archive, which honours export-ignore.
  Solution: export with git ls-tree and git cat-file.
- **N2. UPHELD.** S1 L1 D1 = 1, caveat. Cosmetic.
- **N3. DUPLICATE of N1.** The same file, the same cause.
"""


def last(verdict, head=HEAD, body=""):
    return f"""\
# Alien review: PR #1 @ 0123456, last say: Astra

{body}
## Verdict
{verdict}
head {head}
"""


def request(step, pass_="last", reviewer="astra", referee="gemini", author="anthropic", commit=HEAD, retry=""):
    rule = f"{step}-{referee}-rule{retry}"
    names = "" if pass_ == "find" else f"list: {rule}-findings.md\n"
    names += f"rule: {rule}.md\n" if pass_ == "last" else ""
    return f"""\
<!-- alien-review
policy: {lineup.POLICY}
author: {author}
mode: {"plan" if step == "PLAN-2" else "build"}
step: {step}
pass: {pass_}
reviewer: {reviewer}
commit: {commit}
base: {BASE}
{names}-->
# Alien review
"""


def finder(reviewer, step, letter):
    text = {"A": ASTRA, "G": GEMINI}[letter].format(step=step)
    want = lineup.REVIEWERS[reviewer].letter
    return re.sub(rf"\b{letter}([0-9])", rf"{want}\1", text)


class CheckTest(unittest.TestCase):
    def files(self, step="BUILD-5", ruling=RULING, last_say=None, req=None, astra=None, gemini=None, author="anthropic"):
        """A whole set for the author's row, its list in the finders' own order so the ids are known."""
        _, row = lineup.lineup([author])
        texts = {f"{step}-{row.finders[0]}-find.md": astra or finder(row.finders[0], step, "A"),
                 f"{step}-{row.finders[1]}-find.md": gemini or finder(row.finders[1], step, "G")}
        found = merge.read_all(texts)
        ids = {f"N{n}": {"record": name, "id": ident} for n, (name, ident) in enumerate(found, 1)}
        rule, say = f"{step}-{row.referee}-rule", f"{step}-{row.last}-last"
        files = {**texts, f"{rule}.md": ruling.format(step=step),
                 f"{rule}-findings.md": merge.render(found, list(found)),
                 f"{rule}-map.json": json.dumps({"records": sorted(texts), "ids": ids}),
                 f"{rule}-request.md": request(step, "rule", row.referee, row.referee, author),
                 f"{say}.md": last_say if last_say is not None else last("GOTO BUILD-1"),
                 f"{say}-request.md": req or request(step, "last", row.last, row.referee, author)}
        for name in row.finders:
            files[f"{step}-{name}-find-request.md"] = request(step, "find", name, author=author)
        return files

    def flags(self, files, step="BUILD-5", author="anthropic"):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        for name, text in files.items():
            with open(os.path.join(d, name), "w") as f:
                f.write(text)
        _, row = lineup.lineup([author])
        return check.check(os.path.join(d, f"{step}-{row.last}-last.md"), author, row)

    def records(self, step="BUILD-5", **kw):
        return self.flags(self.files(step, **kw), step, kw.get("author", "anthropic"))

    def assertFlag(self, flags, part):
        self.assertTrue(any(part in f for f in flags), f"no flag containing {part!r} in {flags}")

    # A well-formed set passes.

    def test_build_back_to_build_1_over_a_fixed_finding_passes(self):
        self.assertEqual(self.records(), [])

    def test_a_ruling_carried_forward_and_a_duplicate_of_an_id_pass(self):
        flags = self.records(last_say=last("GOTO BUILD-1", body="No change to the rulings.\n"))
        self.assertEqual(flags, [])

    def test_an_overturn_that_dismisses_the_fixed_finding_lets_build_go_to_ship(self):
        body = "- **N1. DISMISSED.** The export already uses ls-tree.\n"
        self.assertEqual(self.records(last_say=last("GOTO SHIP-1", body=body)), [])

    def test_a_rejected_solution_with_its_replacement_passes(self):
        body = "- **N1.**\n  Solution: export with git ls-tree -z, and check each blob's size.\n"
        self.assertEqual(self.records(last_say=last("GOTO BUILD-1", body=body)), [])

    def test_open_with_goto_plan_1_passes(self):
        body = "- **N1.**\n  OPEN: no export keeps symlinks and reads attributes both.\n"
        self.assertEqual(self.records(last_say=last("GOTO PLAN-1", body=body)), [])

    # PLAN-2: The referee's solutions are applied before the last say.

    def test_plan_goes_to_plan_3_over_a_fixed_finding_whose_solution_stands(self):
        self.assertEqual(self.records("PLAN-2", last_say=last("GOTO PLAN-3")), [])

    def test_plan_to_plan_3_is_flagged_once_that_solution_is_rejected(self):
        body = "- **N1.**\n  Solution: a different export.\n"
        flags = self.records("PLAN-2", last_say=last("GOTO PLAN-3", body=body))
        self.assertFlag(flags, "N1")
        self.assertFlag(flags, "forward")

    def test_plan_to_plan_3_is_flagged_over_a_finding_the_last_say_raised_to_a_blocker(self):
        body = "- **N2. UPHELD.** S5 L2 D3 = 30, blocker. It reaches the owner's login.\n  Solution: drop it.\n"
        flags = self.records("PLAN-2", last_say=last("GOTO PLAN-3", body=body))
        self.assertFlag(flags, "N2")

    # Flags.

    def test_a_finding_with_no_final_ruling_is_flagged(self):
        ruling = RULING.replace("- **N2. UPHELD.** S1 L1 D1 = 1, caveat. Cosmetic.\n", "")
        self.assertFlag(self.records(ruling=ruling), "N2: no ruling")

    def test_a_line_outside_the_grammar_is_flagged(self):
        ruling = RULING + "- **N3 UPHELD** S1 L1 D1 = 1 caveat.\n"
        self.assertFlag(self.records(ruling=ruling), "outside the grammar")

    def test_a_no_findings_ruling_with_bullet_notes_passes(self):
        astra = ASTRA.split("## Findings")[0] + "## Findings\nNone.\n\n## Not checked\nREVIEW COMPLETE x\n"
        gemini = GEMINI.split("## Findings")[0] + "## Findings\nNone.\n\n## Not checked\nREVIEW COMPLETE y\n"
        ruling = ("# Alien review: PR #1 @ 0123456, {step}, referee\n\n"
                 "Neither finder made a finding, so there is nothing to rule on.\n\n"
                 "- **Checked:** the diff against the ticket's criteria.\n"
                 "- **Read:** `tree/AGENTS.md` and `tree/.agents/principles.md`.\n"
                 "- **Re-checked AC2:** the cycle log.\n")
        flags = self.records(astra=astra, gemini=gemini, ruling=ruling, last_say=last("GOTO SHIP-1"))
        self.assertEqual(flags, [])

    def test_a_malformed_ruling_beside_notes_in_a_rule_record_is_flagged(self):
        malformed = ["- **N2 DISMISSED** No reason.", "- **n2. UPHELD.** S1 L1 D1 = 1, caveat.",
                     "- **NN2. UPHELD.** S5 L2 D3 = 30, blocker.", "- **N-2. UPHELD.** S5 L2 D3 = 30, blocker.",
                     "- **N2DISMISSED.** Run together.",
                     "- **Checked:** N2's fix."]  # a note's label, but it names an id, so it is a ruling
        flags = self.records(ruling=RULING + "- **Checked:** the export.\n" + "".join(m + "\n" for m in malformed))
        for m in malformed:
            self.assertFlag(flags, f"outside the grammar: {m}")
        self.assertFalse(any("the export" in f for f in flags), flags)

    def test_a_last_say_with_a_malformed_id_is_flagged(self):
        body = "- **n2. UPHELD.** S5 L2 D3 = 30, blocker.\n"
        self.assertFlag(self.records(last_say=last("GOTO BUILD-1", body=body)), "the last say: a line outside the grammar")

    def test_a_note_bullet_in_the_last_say_is_still_flagged(self):
        body = "- **Checked:** the rulings.\n"
        self.assertFlag(self.records(last_say=last("GOTO BUILD-1", body=body)), "the last say: a line outside the grammar")

    def test_a_ruling_for_an_id_no_finder_made_is_flagged(self):
        ruling = RULING + "- **N9. DISMISSED.** Nothing.\n"
        self.assertFlag(self.records(ruling=ruling), "N9")

    def test_an_upheld_fixed_finding_with_no_solution_or_open_is_flagged(self):
        ruling = RULING.replace("  Solution: export with git ls-tree and git cat-file.\n", "")
        self.assertFlag(self.records(ruling=ruling), "N1: upheld fixed with no Solution: or OPEN:")

    def test_open_with_any_verdict_but_plan_1_is_flagged(self):
        body = "- **N1.**\n  OPEN: unresolved.\n"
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
        ruling = RULING.replace("S1 L1 D1 = 1, caveat", "S5 L2 D1 = 10, caveat")
        self.assertFlag(self.records(ruling=ruling), "N2: S5 L2 is a blocker")

    def test_a_caveat_scored_27_or_more_is_flagged(self):
        ruling = RULING.replace("S1 L1 D1 = 1, caveat", "S3 L3 D3 = 27, caveat")
        self.assertFlag(self.records(ruling=ruling), "N2: 27 or more is fixed")

    def test_a_fixed_finding_scored_under_27_is_flagged(self):
        ruling = RULING.replace("S1 L1 D1 = 1, caveat", "S2 L3 D4 = 24, fixed")
        self.assertFlag(self.records(ruling=ruling), "N2: under 27 is a caveat, not fixed (24)")

    def test_fixed_at_27_and_a_blocker_under_27_are_not_flagged_as_under_27(self):
        # The last is a blocker classed fixed: it is told it is a blocker, not that it is a caveat.
        for scores in ("S3 L3 D3 = 27, fixed", "S5 L2 D1 = 10, blocker", "S5 L2 D1 = 10, fixed"):
            flags = self.records(ruling=RULING.replace("S1 L1 D1 = 1, caveat", scores))
            self.assertFalse(any("under 27" in f for f in flags), flags)
        self.assertFlag(flags, "N2: S5 L2 is a blocker, not fixed")

    def test_the_class_is_judged_on_the_product_not_the_typed_score(self):
        for typed, said in (("S3 L3 D3 = 9, fixed", "9 is not 3 x 3 x 3"), ("S1 L1 D1 = 27, caveat", "27 is not 1 x 1 x 1")):
            flags = self.records(ruling=RULING.replace("S1 L1 D1 = 1, caveat", typed))
            self.assertFlag(flags, f"N2: {said}")
            self.assertFalse(any("under 27" in f or "27 or more" in f for f in flags), flags)

    def test_a_blocker_classed_caveat_is_told_only_that_it_is_a_blocker(self):
        flags = self.records(ruling=RULING.replace("S1 L1 D1 = 1, caveat", "S5 L2 D3 = 30, caveat"))
        self.assertFlag(flags, "N2: S5 L2 is a blocker, not caveat")
        self.assertFalse(any("27 or more" in f for f in flags), flags)

    def test_a_score_that_is_not_the_product_is_flagged(self):
        ruling = RULING.replace("S1 L1 D1 = 1, caveat", "S1 L1 D2 = 1, caveat")
        self.assertFlag(self.records(ruling=ruling), "N2: 1 is not 1 x 1 x 2")

    def test_a_duplicate_of_an_unknown_id_is_flagged(self):
        ruling = RULING.replace("DUPLICATE of N1", "DUPLICATE of N7")
        self.assertFlag(self.records(ruling=ruling), "N3: a duplicate of N7")

    def test_duplicates_that_lead_back_to_themselves_are_flagged_and_a_chain_is_not(self):
        n1 = RULING[RULING.index("- **N1."):RULING.index("- **N2.")]
        for of in ("N1", "N3"):
            flags = self.records(ruling=RULING.replace(n1, f"- **N1. DUPLICATE of {of}.** The same.\n"))
            self.assertFlag(flags, "N1: its duplicates lead back to themselves")
        chain = RULING.replace("- **N2. UPHELD.** S1 L1 D1 = 1, caveat.", "- **N2. DUPLICATE of N3.**")
        self.assertEqual(self.records(ruling=chain), [])

    def test_a_finders_record_with_a_finding_the_list_would_lose_is_flagged(self):
        files = self.files()
        files["BUILD-5-astra-find.md"] = files["BUILD-5-astra-find.md"].replace("### A2. ", "## A2. ")
        self.assertFlag(self.flags(files), "BUILD-5-astra-find.md: not a finding's heading")

    def test_a_record_the_request_names_but_is_missing_is_flagged(self):
        flags = self.records(req=request("BUILD-5", retry="-retry-9"))
        self.assertFlag(flags, "the referee's record the request names is missing")
        self.assertFlag(flags, "a file of the merged list is missing")

    def test_a_request_with_no_merged_list_is_flagged(self):
        req = request("BUILD-5").replace("list: BUILD-5-gemini-rule-findings.md\n", "")
        self.assertFlag(self.records(req=req), "one ruling and its merged list")

    def test_a_last_say_given_a_finders_record_is_flagged(self):
        req = request("BUILD-5").replace("list: ", "find: BUILD-5-astra-find.md\nlist: ")
        self.assertFlag(self.records(req=req), "names find: BUILD-5-astra-find.md")

    def test_a_retry_named_set_passes(self):
        files = self.files(req=request("BUILD-5", retry="-retry-1"))
        renamed = {n.replace("gemini-rule", "gemini-rule-retry-1").replace("astra-find", "astra-find-retry-2"):
                   t.replace("astra-find.md", "astra-find-retry-2.md") for n, t in files.items()}
        ruled = "BUILD-5-gemini-rule-retry-1-request.md"
        self.assertFlag(self.flags(renamed), "its request names the lists BUILD-5-gemini-rule-findings.md")
        renamed[ruled] = renamed[ruled].replace("rule-findings", "rule-retry-1-findings")
        self.assertEqual(self.flags(renamed), [])

    # The lineup.

    def test_every_authors_row_passes_in_build_and_in_plan(self):
        for author in lineup.AUTHORS:
            self.assertEqual(self.records(author=author), [], author)
            self.assertEqual(self.records("PLAN-2", author=author, last_say=last("GOTO PLAN-3")), [], author)

    def test_a_set_made_for_another_author_is_flagged(self):
        files = self.files(author="human")  # the same finders and last say, and another referee
        self.assertFlag(self.flags(files), "its author is human, not anthropic")

    def test_a_reviewer_outside_the_row_is_flagged(self):
        req = request("BUILD-5", referee="fable")
        self.assertFlag(self.records(req=req), "BUILD-5-fable-rule.md is not a record of this step's gemini-rule")
        req = request("BUILD-5", reviewer="gemini")
        self.assertFlag(self.records(req=req), "not the last say's")

    def test_a_record_whose_request_is_missing_or_names_another_author_or_pass_is_flagged(self):
        for name in ("BUILD-5-astra-find", "BUILD-5-gemini-find", "BUILD-5-gemini-rule"):
            files = self.files()
            text = files.pop(f"{name}-request.md")
            self.assertFlag(self.flags(files), f"{name}.md: its request is missing")
            files[f"{name}-request.md"] = text.replace("author: anthropic", "author: google")
            self.assertFlag(self.flags(files), f"{name}.md: its author is google")
            files[f"{name}-request.md"] = text.replace("step: BUILD-5", "step: PLAN-2")
            self.assertFlag(self.flags(files), f"{name}.md: its request is PLAN-2")

    def test_a_record_of_another_commit_or_base_or_of_none_is_flagged(self):
        for name in ("BUILD-5-astra-find", "BUILD-5-gemini-find", "BUILD-5-gemini-rule"):
            for field, value in (("commit", HEAD), ("base", BASE)):
                files = self.files()
                text = files[f"{name}-request.md"]
                files[f"{name}-request.md"] = text.replace(f"{field}: {value}", f"{field}: {'c' * 40}")
                self.assertFlag(self.flags(files), f"its {field} is ")
                files[f"{name}-request.md"] = text.replace(f"{field}: {value}\n", "")
                self.assertFlag(self.flags(files), f"{name}.md: it names no {field}")
        self.assertFlag(self.records(req=request("BUILD-5").replace(f"base: {BASE}\n", "")), "names no base")

    def test_a_plans_last_say_reads_the_amended_commit_on_the_same_base(self):
        amended = "c" * 40
        req, say = request("PLAN-2", commit=amended), last("GOTO PLAN-3", head=amended)
        self.assertEqual(self.records("PLAN-2", req=req, last_say=say), [])
        self.assertFlag(self.records("PLAN-2", req=req.replace(BASE, "d" * 40), last_say=say), "its base is")

    def test_a_ruling_on_anything_but_its_merged_list_is_flagged(self):
        name, own = "BUILD-5-gemini-rule-request.md", "list: BUILD-5-gemini-rule-findings.md\n"
        for other, said in (("", "names the lists none"), (own.replace("rule", "rule-retry-1"), "names the lists"),
                            (own + "find: BUILD-5-astra-find.md\n", "names find: BUILD-5-astra-find.md"),
                            (own + "rule: BUILD-5-gemini-rule.md\n", "names rule: BUILD-5-gemini-rule.md")):
            files = self.files()
            files[name] = files[name].replace(own, other)
            self.assertFlag(self.flags(files), said)

    def test_a_record_with_no_policy_is_history_only_and_another_policy_is_flagged(self):
        flags = self.records(req=request("BUILD-5").replace(f"policy: {lineup.POLICY}\n", ""))
        self.assertEqual(len(flags), 1)
        self.assertFlag(flags, "history only")
        flags = self.records(req=request("BUILD-5").replace(f"policy: {lineup.POLICY}\n", "policy: 0\n"))
        self.assertFlag(flags, "its policy is 0")

    def test_an_altered_lost_or_missing_list_or_map_is_flagged(self):
        name, map_name = "BUILD-5-gemini-rule-findings.md", "BUILD-5-gemini-rule-map.json"
        files = self.files()
        self.assertFlag(self.flags({**files, name: files[name].replace("A typo", "A defect")}), "unchanged but for")
        mapping = json.loads(files[map_name])
        del mapping["ids"]["N3"]
        self.assertFlag(self.flags({**files, map_name: json.dumps(mapping)}), "exactly once")
        for bad in ("{", "[]", '{"records": ["../x", "BUILD-5-astra-find.md"], "ids": {}}',
                    '{"records": ["BUILD-5-astra-find.md", "BUILD-5-fable-find.md"], "ids": {}}'):
            self.assertFlag(self.flags({**files, map_name: bad}), "map")
        for gone in (name, map_name, "BUILD-5-astra-find.md"):
            self.assertFlag(self.flags({n: t for n, t in files.items() if n != gone}), "missing")

    def test_a_finding_under_another_finders_letter_is_flagged(self):
        files = self.files()
        files["BUILD-5-astra-find.md"] = files["BUILD-5-astra-find.md"].replace("### A2.", "### G2.")
        self.assertFlag(self.flags(files), "BUILD-5-astra-find.md: not a finding's heading")

    def test_the_command_needs_an_author_that_has_a_lineup(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        for name, text in self.files().items():
            with open(os.path.join(d, name), "w") as f:
                f.write(text)
        say, script = os.path.join(d, "BUILD-5-astra-last.md"), os.path.join(SCRIPTS, "alien-review")
        for args, code, said in ((["--author", "anthropic"], 0, "records well-formed"), ([], 2, "no author"),
                                 (["--author", "human"], 1, "its author is anthropic, not human"),
                                 (["--author", "openai", "--author", "google"], 2, "google and openai")):
            done = subprocess.run(["bash", script, "--check", say, *args], capture_output=True, text=True)
            self.assertEqual(done.returncode, code, done.stderr)
            self.assertIn(said, done.stdout + done.stderr)

    def test_a_request_that_is_not_the_last_say_is_flagged(self):
        req = request("BUILD-5").replace("pass: last", "pass: find")
        self.assertFlag(self.records(req=req), "not the last say's")

    def test_a_record_name_outside_the_folder_or_another_step_is_flagged(self):
        for name in ("../BUILD-5-gemini-rule.md", "PLAN-2-gemini-rule.md"):
            req = request("BUILD-5").replace("rule: BUILD-5-gemini-rule.md", f"rule: {name}")
            self.assertFlag(self.records(req=req), "not a record of this step")

    def test_a_flag_holds_no_terminal_control_character(self):
        ruling = RULING + "- **N3 UPHELD** \x1b]0;planted\x07 S1.\n"
        flags = self.records(ruling=ruling)
        self.assertTrue(flags and all("\x1b" not in f and "\x07" not in f for f in flags), flags)


if __name__ == "__main__":
    unittest.main()
