"""Tests for the scoring and finding evals. No model is called: stand-in tools answer."""
import json
import os
import stat
import sys
import tempfile
import time
import unittest
from unittest import mock

EVALS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "evals")
sys.path.insert(0, EVALS)
import make_samples  # noqa: E402
import makers  # noqa: E402
import report  # noqa: E402
import run  # noqa: E402
import score  # noqa: E402

BASE = {"loss": "redo", "often": "sometimes", "notice": "silent", "shown": "yes", "product": "core", "part": "core"}


def facts(**kw):
    return {**BASE, **kw}


class ScoreTest(unittest.TestCase):
    def test_every_word_has_its_points_and_its_meaning(self):
        for key, points in (("loss", score.LOSS), ("often", score.OFTEN), ("notice", score.NOTICE)):
            self.assertEqual(set(points), set(score.FACTS[key]) - {"unknown"})
        for key in ("product", "part"):
            self.assertEqual(set(score.IMPORTANCE), set(score.FACTS[key]))

    def test_each_fact_adds_its_points(self):
        for key, points in (("loss", score.LOSS), ("often", score.OFTEN), ("notice", score.NOTICE)):
            for word, value in points.items():
                own = {"loss": 4, "often": -2, "notice": 2}
                self.assertEqual(score.harm(facts(**{key: word})), (sum({**own, key: value}.values()),) * 2, word)

    def test_the_bar_follows_both_importances(self):
        self.assertEqual([score.bar(facts(product=a, part=b)) for a in score.IMPORTANCE for b in score.IMPORTANCE],
                         [4, 5, 6, 5, 6, 7, 6, 7, 8])

    def test_the_edges_of_the_bar(self):
        self.assertEqual(score.action(facts()), "fix")                                    # 4 at a bar of 4
        self.assertEqual(score.action(facts(notice="later")), "close")                    # 3
        self.assertEqual(score.action(facts(notice="at_once")), "note")                   # 2
        self.assertEqual(score.action(facts(part="supporting")), "close")                 # 4 at a bar of 5
        self.assertEqual(score.action(facts(part="extra")), "note")                       # 4 at a bar of 6

    def test_an_unknown_fact_spans_the_bar_or_does_not(self):
        self.assertEqual(score.harm(facts(often="unknown")), (1, 6))
        self.assertEqual(score.action(facts(often="unknown")), "investigate")
        self.assertEqual(score.action(facts(loss="cosmetic", often="unknown")), "note")
        self.assertEqual(score.action(facts(loss="down", often="always", notice="unknown")), "fix")

    def test_an_unproven_finding_is_never_a_fix(self):
        for loss in score.LOSS:
            for often in score.FACTS["often"]:
                self.assertNotEqual(score.action(facts(loss=loss, often=often, shown="no")), "fix")
        self.assertEqual(score.action(facts(shown="no")), "investigate")
        self.assertEqual(score.action(facts(shown="no", notice="at_once")), "note")

    def test_permanent_harm_is_fixed_or_investigated_however_rare_or_minor(self):
        least = facts(loss="permanent", often="contrived", notice="at_once", product="extra", part="extra")
        self.assertEqual(score.action(least), "fix")
        self.assertEqual(score.action({**least, "shown": "no"}), "investigate")

    def test_todays_marks_keep_todays_rule(self):
        for s, l, d, want in ((3, 3, 3, "fix"), (5, 1, 5, "note"), (5, 2, 1, "fix"), (4, 2, 3, "note")):
            self.assertEqual(score.marks_action({"S": s, "L": l, "D": d}), want)

    def test_an_answer_outside_the_words_or_marks_is_told(self):
        self.assertIsNone(score.bad_facts(facts()))
        for bad in (facts(loss="bad"), facts(shown="unknown"), facts(often=["rare"]), {"loss": "redo"}, "redo", None):
            self.assertIsNotNone(score.bad_facts(bad))
        self.assertIsNone(score.bad_marks({"S": 1, "L": 5, "D": 3}))
        for bad in ({"S": 0, "L": 1, "D": 1}, {"S": True, "L": 1, "D": 1}, {"S": "3", "L": 1, "D": 1}, {"S": 1}, []):
            self.assertIsNotNone(score.bad_marks(bad))


class DataTest(unittest.TestCase):
    def test_the_problems_are_forty_and_split_before_any_tuning(self):
        problems = run.load(run.PROBLEMS)
        self.assertEqual([p["id"] for p in problems], list(range(1, 41)))
        self.assertEqual([p["part"] for p in problems], ["tune"] * 24 + ["check"] * 16)
        self.assertTrue(all(p["answer"] in (None, *run.WORDS) for p in problems))

    def test_the_samples_are_the_ones_the_script_writes_and_no_prompt_holds_a_key(self):
        samples = run.load(run.SAMPLES)
        self.assertEqual(samples, make_samples.build())
        self.assertEqual(sum(s["key"] is None for s in samples), 3)
        for s in samples:
            if s["key"]:
                self.assertTrue(1 <= s["key"]["from"] <= s["key"]["to"] <= len(s["code"]))
                self.assertLessEqual(set(s["key"]["loss"]), set(score.LOSS))
                self.assertNotIn(s["key"]["risk"], run.finding_prompt(s))

    def test_marks_are_copied_from_the_file_and_a_wrong_one_is_refused(self):
        problems = [{"id": 1, "text": "One."}, {"id": 2, "text": "Two."}, {"id": 3, "text": "Three."}]
        text = "After `Answer:` write\n\n1. One.\n\n   Answer: **Fix**\n\n2. Two.\n\n   Answer:\n\n3. Three.\n\n   Answer: note\n"
        self.assertEqual(run.read_marks(text, problems), {1: "fix", 3: "note"})
        for a, b in (("note", "maybe"), ("Three.", "Other.")):
            with self.assertRaises(ValueError):
                run.read_marks(text.replace(a, b), problems)


class CallTest(unittest.TestCase):
    """The makers' tools are stand-ins, first on the PATH."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        patch = mock.patch.dict(os.environ, {"PATH": self.dir.name + os.pathsep + os.environ["PATH"]})
        patch.start()
        self.addCleanup(patch.stop)

    def tool(self, body, name="claude"):
        path = os.path.join(self.dir.name, name)
        with open(path, "w") as f:
            f.write("#!/bin/sh\n" + body)
        os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)

    def test_each_maker_gets_the_question_in_an_empty_folder(self):
        self.tool('ls -A | wc -l; cat')
        self.tool('ls -A | wc -l; for a; do last=$a; done; echo "$last"', "agy")
        self.tool('while [ "$1" != -o ]; do shift; done; { ls -A | wc -l; cat; } > "$2"; echo noise', "codex")
        for maker in makers.MODELS:
            self.assertEqual(makers.ask(maker, "the question").split(), ["0", "the", "question"], maker)

    def test_a_failure_a_missing_tool_and_a_slow_one_are_told(self):
        self.tool("echo broken >&2; exit 3")
        with self.assertRaisesRegex(makers.Failed, "exited 3: broken"):
            makers.ask("fable", "q")
        with mock.patch.dict(makers.TOOLS, fable="no-such-tool"), self.assertRaisesRegex(makers.Failed, "did not start"):
            makers.ask("fable", "q")
        self.tool("sleep 60 & wait")
        began = time.monotonic()
        with mock.patch.object(makers.subprocess.Popen, "communicate", autospec=True,
                               side_effect=quick(makers.subprocess.Popen.communicate)):
            with self.assertRaisesRegex(makers.Failed, "no answer"):
                makers.ask("fable", "q")
        self.assertLess(time.monotonic() - began, 10)

    def test_an_answer_is_whole_or_the_run_fails(self):
        problems = [{"id": 1, "text": "a"}, {"id": 2, "text": "b"}]
        good = json.dumps({"1": BASE, "2": BASE})
        self.assertEqual(set(run.read_scores(f"Here:\n```json\n{good}\n```", "facts", problems)), {1, 2})
        for bad in ("", "no", json.dumps({"1": BASE}), json.dumps({"1": BASE, "2": BASE, "3": BASE}),
                    json.dumps({"1": BASE, "2": facts(loss="?")}), "[]"):
            with self.assertRaises(makers.Failed):
                run.read_scores(bad, "facts", problems)

    def test_a_finding_needs_a_name_and_a_line_of_the_code(self):
        sample = {"code": ["a", "b"]}
        self.assertEqual(run.read_findings('{"findings": []}', sample), [])
        good = {**BASE, "risk": "r", "line": 2}
        self.assertEqual(run.read_findings(json.dumps({"findings": [good]}), sample), [good])
        for bad in ({**good, "line": 3}, {**good, "line": "2"}, {**good, "risk": None}, {**good, "loss": "?"}, 1):
            with self.assertRaises(makers.Failed):
                run.read_findings(json.dumps({"findings": [bad]}), sample)
        with self.assertRaises(makers.Failed):
            run.read_findings("{}", sample)

    def test_one_failed_run_is_reported_and_the_others_count(self):
        def answer(maker, prompt, timeout=0):
            if maker == "gemini":
                raise makers.Failed("no login")
            one = {"S": 3, "L": 3, "D": 3} if '"S"' in prompt else BASE
            return json.dumps({str(p["id"]): one for p in run.load(run.PROBLEMS)})
        out = os.path.join(self.dir.name, "out")
        with mock.patch.object(makers, "ask", answer), mock.patch("builtins.print") as said:
            self.assertEqual(run.main(["scoring", "--out", out]), 1)
        text = said.call_args[0][0]
        self.assertIn("8 usable, 4 failed", text)
        self.assertIn("gemini 1: no login", text)
        self.assertIn("fix or not, different makers: 100%", text)
        self.assertEqual(run.show(out, False), text)
        with self.assertRaises(FileExistsError):
            run.main(["scoring", "--out", out])


def quick(real):
    """communicate(), whose first wait is short."""
    def call(self, given=None, timeout=None):
        return real(self, given, timeout=0.3 if timeout else None)
    return call


class ReportTest(unittest.TestCase):
    PROBLEMS = [{"id": 1, "part": "tune", "text": "one", "answer": "fix"}, {"id": 2, "part": "check", "text": "two", "answer": None}]

    def test_agreement_within_a_maker_between_makers_and_with_the_owner(self):
        yes, no = facts(), facts(loss="cosmetic")
        runs = {("a", 1): {1: yes, 2: yes}, ("a", 2): {1: yes, 2: no}, ("b", 1): {1: no, 2: no}}
        got = report.agreement(runs, score.action)
        self.assertEqual((sum(got["same model twice"]), len(got["same model twice"])), (1, 2))
        self.assertEqual((sum(got["different makers"]), len(got["different makers"])), (1, 4))
        self.assertEqual(report.with_owner(runs, "facts", self.PROBLEMS, "tune"), [True, True, False])
        self.assertEqual(report.with_owner(runs, "facts", self.PROBLEMS, "check"), [])

    def test_the_problems_are_named_only_when_asked(self):
        answers = {("facts", "a", 1): {1: facts(), 2: facts()}, ("facts", "b", 1): {1: facts(), 2: facts(loss="cosmetic")}}
        short, full = (report.scoring(answers, {}, self.PROBLEMS, d) for d in (False, True))
        self.assertNotIn("two", short)
        self.assertIn("2. [unmarked] two", full)
        self.assertNotIn("1. [fix] one", full)
        self.assertIn("has not marked", short)

    def test_a_finding_is_found_unclear_missed_invented_or_clean(self):
        sample = {"key": {"from": 4, "to": 5, "loss": ["permanent"]}}
        hit, wrong, away = facts(line=3, loss="permanent"), facts(line=6), facts(line=9, loss="permanent")
        self.assertEqual(report.judge(sample, [hit, wrong]), ("found", []))
        self.assertEqual(report.judge(sample, [wrong, away]), ("unclear", [away]))
        self.assertEqual(report.judge(sample, [away]), ("missed", [away]))
        self.assertEqual(report.judge(sample, []), ("missed", []))
        self.assertEqual(report.judge({"key": None}, [])[0], "clean")
        self.assertEqual(report.judge({"key": None}, [hit])[0], "invented")


if __name__ == "__main__":
    unittest.main()
