"""Tests for what the runner accepts and what it puts in a pass's folder. No sandbox: these run anywhere."""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "alien-review", "scripts"))
from alien_review import lineup, merge, run  # noqa: E402

PASSES = [(p, r) for p in ("find", "rule", "last") for r in lineup.REVIEWERS]


def git(repo, *args):
    env = {"PATH": os.environ["PATH"], "HOME": repo, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid", "GIT_CONFIG_NOSYSTEM": "1"}
    return subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True, text=True, env=env).stdout


class PassInputsTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)
        self.repo, self.dir = os.path.join(self.root, "repo"), os.path.join(self.root, "records")
        os.makedirs(self.repo)
        os.makedirs(self.dir)
        git(self.repo, "init", "-q")
        with open(os.path.join(self.repo, "README.md"), "w") as f:
            f.write("readme\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "base")
        self.sha = git(self.repo, "rev-parse", "HEAD").strip()

    def parse(self, mode, pass_, reviewer, authors, *extra):
        argv = [mode, pass_, reviewer, self.sha, "--base", self.sha, "--repo", self.repo, "--out", self.dir]
        return run.parse([*argv, *(a for author in authors for a in ("--author", author)), *extra])

    def refused(self, *args):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as e:
            self.parse(*args)
        self.assertEqual(e.exception.code, 2)
        return err.getvalue()

    def write(self, name, text):
        path = os.path.join(self.dir, name)
        with open(path, "w") as f:
            f.write(text)
        return path

    def finder(self, reviewer, step="BUILD-5", author="anthropic", retry="", commit=None, base=None):
        letter = lineup.REVIEWERS[reviewer].letter
        self.write(f"{step}-{reviewer}-find{retry}-request.md",
                   f"<!-- alien-review\npolicy: {lineup.POLICY}\nauthor: {author}\nstep: {step}\npass: find\n"
                   f"reviewer: {reviewer}\ncommit: {commit or self.sha}\nbase: {base or self.sha}\n-->\n")
        return self.write(f"{step}-{reviewer}-find{retry}.md",
                          f"# finder: {reviewer}\n\n## Findings\n### {letter}1. Found by one of them\n- Fix: x\n")

    def ruling(self, author="anthropic", step="BUILD-5"):
        """The rule pass's files, as the runner keeps them; returns the ruling's path."""
        _, row = lineup.lineup([author])
        given = [a for f in row.finders for a in ("--given", self.finder(f, step, author))]
        a = self.parse("plan" if step == "PLAN-2" else "build", "rule", row.referee, [author], *given)
        work = tempfile.mkdtemp(dir=self.root)
        folder, _, text = run.prepare(a, work)
        run.keep(a, work, folder, "# the ruling\n", text)
        return os.path.join(self.dir, f"{step}-{row.referee}-rule.md"), folder

    # Who may run.

    def test_each_row_takes_its_four_passes_and_no_other_in_plan_and_in_build(self):
        for mode in ("plan", "build"):
            for author in lineup.AUTHORS:
                _, row = lineup.lineup([author])
                for pair in PASSES:
                    if pair in row.passes():
                        self.assertEqual(self.parse(mode, *pair, [author]).author, author)
                    else:
                        self.assertIn(f"when {author} wrote the change", self.refused(mode, *pair, [author]))

    def test_no_author_and_two_makers_are_refused_with_the_reason(self):
        self.assertIn("no author", self.refused("build", "find", "astra", []))
        self.assertIn("anthropic and openai", self.refused("build", "find", "gemini", ["openai", "anthropic"]))

    def test_a_retry_cannot_substitute_a_reviewer(self):
        said = self.refused("build", "rule", "fable", ["anthropic"], "--retry", "1")
        self.assertIn("gemini", said)

    # What a pass is given.

    def test_the_referees_folder_holds_the_merged_list_and_no_finders_record(self):
        for author in lineup.AUTHORS:
            _, row = lineup.lineup([author])
            _, folder = self.ruling(author)
            name = f"BUILD-5-{row.referee}-rule-findings.md"
            self.assertEqual(sorted(os.listdir(folder)), sorted([name, "pr.diff", "request.md", "tree"]))
            with open(os.path.join(folder, name)) as f:
                self.assertEqual(sorted(merge.listed(f.read())), ["N1", "N2"])
            with open(os.path.join(folder, "request.md")) as f:
                header = f.read().split("-->")[0]
            self.assertIn(f"policy: {lineup.POLICY}\nauthor: {author}\n", header)
            self.assertIn(f"list: {name}\n", header)
            self.assertNotIn("-find.md", header)

    def test_the_last_say_gets_the_ruling_and_the_same_list_and_never_the_map(self):
        rule, _ = self.ruling()
        diff = self.write("amendment.diff", "a diff\n")
        a = self.parse("build", "last", "astra", ["anthropic"], "--given", rule, "--given", diff)
        folder, _, _ = run.prepare(a, tempfile.mkdtemp(dir=self.root))
        self.assertEqual(sorted(os.listdir(folder)), ["BUILD-5-gemini-rule-findings.md", "BUILD-5-gemini-rule.md",
                                                      "amendment.diff", "pr.diff", "request.md", "tree"])
        with open(os.path.join(folder, "BUILD-5-gemini-rule-findings.md")) as f, \
                open(os.path.join(self.dir, "BUILD-5-gemini-rule-findings.md")) as kept:
            self.assertEqual(f.read(), kept.read())
        with open(os.path.join(self.dir, "BUILD-5-gemini-rule-map.json")) as f:
            self.assertEqual(len(json.load(f)["ids"]), 2)

    def test_a_last_say_without_the_rulings_list_beside_it_fails(self):
        rule, _ = self.ruling()
        os.remove(os.path.join(self.dir, "BUILD-5-gemini-rule-findings.md"))
        self.fails(["last", "astra"], [rule], "not a plain file")

    def test_a_last_say_is_not_given_a_list_that_is_not_its_records(self):
        rule, _ = self.ruling()
        kept = os.path.join(self.dir, "BUILD-5-gemini-rule-findings.md")
        with open(kept) as f:
            text = f.read()
        self.write(kept, text.replace("Found by one", "Altered by one", 1))
        self.fails(["last", "astra"], [rule], "not the finders' findings")
        self.write(kept, text)
        os.remove(os.path.join(self.dir, "BUILD-5-gemini-rule-map.json"))
        self.fails(["last", "astra"], [rule], "is missing: BUILD-5-gemini-rule-map.json")

    def test_a_pipe_for_a_map_or_a_request_is_refused_and_does_not_hang(self):
        rule, _ = self.ruling()
        for name, said in (("BUILD-5-gemini-rule-map.json", "map.json"), ("BUILD-5-gemini-rule-request.md", "request")):
            os.remove(os.path.join(self.dir, name))
            os.mkfifo(os.path.join(self.dir, name))
            self.fails(["last", "astra"], [rule], said)

    def test_a_negative_retry_is_refused(self):
        self.assertIn("retry", self.refused("build", "find", "astra", ["anthropic"], "--retry", "-1"))

    def test_the_merged_list_is_scanned_for_secrets_with_the_rule_pass(self):
        given = [x for f in ("astra", "gemini") for x in ("--given", self.finder(f))]
        a = self.parse("build", "rule", "gemini", ["anthropic"], *given)
        work = tempfile.mkdtemp(dir=self.root)
        folder, _, _ = run.prepare(a, work)
        self.assertTrue(any("Found by one of them" in text for text in run.side_files(a, work, folder)))

    def test_a_given_record_of_another_author_or_with_no_request_fails(self):
        good = self.finder("astra")
        self.fails(["rule", "gemini"], [good, self.finder("gemini", author="human")], "its author is human")
        gemini = self.finder("gemini")
        os.remove(os.path.join(self.dir, "BUILD-5-gemini-find-request.md"))
        self.fails(["rule", "gemini"], [good, gemini], "its request is missing")

    def test_a_given_record_of_another_commit_or_base_fails(self):
        for stale in ({"commit": "c" * 40}, {"base": "c" * 40}):
            field = next(iter(stale))
            self.fails(["rule", "gemini"], [self.finder("astra", **stale), self.finder("gemini")], f"its {field} is ccc")
        rule, _ = self.ruling()
        beside = rule[:-3] + "-request.md"
        with open(beside) as f:
            text = f.read()
        self.write(beside, text.replace(f"commit: {self.sha}", "commit: " + "c" * 40))
        self.fails(["last", "astra"], [rule], "its commit is ccc")

    def test_a_plans_last_say_reads_an_amended_commit_on_the_same_base(self):
        rule, _ = self.ruling(step="PLAN-2")
        base = self.sha
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "amended")
        self.sha = git(self.repo, "rev-parse", "HEAD").strip()
        for given, refused in ((base, False), (self.sha, True)):
            a = self.parse("plan", "last", "astra", ["anthropic"], "--given", rule, "--base", given)
            if refused:
                with self.assertRaisesRegex(run.Failure, "its base is"):
                    run.prepare(a, tempfile.mkdtemp(dir=self.root))
            else:
                run.prepare(a, tempfile.mkdtemp(dir=self.root))

    def test_the_reason_a_record_is_refused_holds_no_terminal_control_character(self):
        bad = self.finder("astra", author="\x1b[2Jx")
        a = self.parse("build", "rule", "gemini", ["anthropic"], "--given", bad, "--given", self.finder("gemini"))
        with self.assertRaises(run.Failure) as e:
            run.prepare(a, tempfile.mkdtemp(dir=self.root))
        self.assertNotIn("\x1b", str(e.exception))

    def test_a_finders_record_a_list_or_a_map_reaches_no_pass_it_is_not_for(self):
        rule, _ = self.ruling()
        for name in ("BUILD-5-astra-find.md", "BUILD-5-gemini-rule-map.json", "BUILD-5-gemini-rule-findings.md"):
            self.fails(["last", "astra"], [rule, os.path.join(self.dir, name)], "rules on")
            for pair in (("find", "gemini"), ("rule", "gemini"), ("last", "astra")):
                said = self.refused("build", *pair, ["anthropic"], "--data", f"Theirs={os.path.join(self.dir, name)}")
                self.assertIn("who found what", said)
        self.fails(["last", "astra"], [rule, self.finder("astra", step="PLAN-2")], "rules on")

    def test_a_finders_record_that_cannot_be_read_fails_the_rule_pass(self):
        bad = self.finder("astra")
        with open(bad, "a") as f:
            f.write("### A2 no dot\n")
        self.fails(["rule", "gemini"], [bad, self.finder("gemini")], "BUILD-5-astra-find.md: not a finding's heading")

    def fails(self, pair, given, said):
        a = self.parse("build", *pair, ["anthropic"], *(x for g in given for x in ("--given", g)))
        with self.assertRaises(run.Failure) as e:
            run.prepare(a, tempfile.mkdtemp(dir=self.root))
        self.assertIn(said, str(e.exception))


if __name__ == "__main__":
    unittest.main()
