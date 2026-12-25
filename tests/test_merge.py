"""Tests for the merged list: both finders' findings under neutral ids, with nothing lost or altered."""
import json
import os
import re
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "alien-review", "scripts"))
from alien_review import lineup, merge  # noqa: E402

ASTRA = """\
# Alien review: PR #1 @ 0123456, BUILD-5, finder: Astra

## Findings
### A1. The export drops a file
- Where: docs/A1.md:10
- Issue: it drops it, unlike A2.

```sh
### not a heading
## nor this
```
- Fix: keep it

### A2. A typo
- Issue: see A1, (A1/A2), and AC2

## Not checked
Astra did not run the tests.
REVIEW COMPLETE x
"""
GEMINI = """\
# Alien review: PR #1 @ 0123456, BUILD-5, finder: Gemini

## Findings
### G1. The export loses a file
- Fix: keep it
REVIEW COMPLETE y
"""
NONE = "# Alien review: x, finder: Gemini\n\n## Findings\nNone.\n\n## Not checked\nREVIEW COMPLETE y\n"
NAMES = ["BUILD-5-astra-find.md", "BUILD-5-gemini-find.md"]


def header(name, author="anthropic", policy="1"):
    step, reviewer, pass_ = re.match(r"(\w+-\d)-(\w+)-(\w+)", name).groups()
    return f"<!-- alien-review\npolicy: {policy}\nauthor: {author}\nstep: {step}\npass: {pass_}\nreviewer: {reviewer}\n-->\n"


class MergeTest(unittest.TestCase):
    def build(self, astra=ASTRA, gemini=GEMINI):
        return merge.build(dict(zip(NAMES, (astra, gemini))))

    def test_every_finding_is_there_once_under_a_neutral_id(self):
        text, mapping = self.build()
        self.assertEqual(sorted(merge.listed(text)), ["N1", "N2", "N3"])
        self.assertEqual(sorted((v["record"], v["id"]) for v in mapping["ids"].values()),
                         [(NAMES[0], "A1"), (NAMES[0], "A2"), (NAMES[1], "G1")])
        for part in ("The export drops a file", "A typo", "The export loses a file", "### not a heading\n## nor this"):
            self.assertEqual(text.count(part), 1, part)

    def test_no_finder_is_named_and_no_old_id_is_left(self):
        text, mapping = self.build()
        for part in ("Astra", "Gemini", "finder:", "Not checked", "REVIEW COMPLETE"):
            self.assertNotIn(part, text)
        new = {v["id"]: k for k, v in mapping["ids"].items()}
        self.assertIn(f"unlike {new['A2']}.", text)
        self.assertIn(f"see {new['A1']}, ({new['A1']}/{new['A2']}), and AC2", text)
        self.assertIn("docs/A1.md:10", text)  # a path is evidence, not an id
        self.assertIsNone(re.search(r"(?<![\w/])[AG][0-9]", text))

    def test_the_order_is_shuffled(self):
        many = "## Findings\n" + "".join(f"### A{n}. t\n- Issue: i\n" for n in range(1, 30))
        orders = {tuple(v["id"] for v in self.build(astra=many)[1]["ids"].values()) for _ in range(5)}
        self.assertGreater(len(orders), 1)

    def test_no_findings_make_an_empty_list(self):
        text, mapping = self.build(astra=NONE)
        self.assertEqual(len(mapping["ids"]), 1)
        self.assertEqual(mapping["records"], NAMES)
        text, mapping = self.build(astra=NONE, gemini=NONE)
        self.assertEqual((merge.listed(text), mapping["ids"]), ([], {}))

    def test_a_record_that_cannot_all_be_read_is_refused(self):
        for bad, said in (
            (ASTRA.replace("### A2. ", "### A2 "), "A2 A typo"),
            (ASTRA.replace("### A2. ", "### G2. "), "G2"),
            (ASTRA.replace("### A2. ", "#### A2. "), "A2"),
            (ASTRA.replace("### A2. ", "### A1. "), "twice"),
            (ASTRA.replace("### A2. ", "## A2. "), "A2. A typo"),
            (ASTRA.replace("### A2. ", "# A2 "), "A2 A typo"),
            (ASTRA.replace("### A2. ", "## **A2.** "), "A2"),
            (ASTRA.replace("### A2. ", " ### A2. "), "A2. A typo"),
            (ASTRA.replace("and AC2\n", "and AC2\n- **A3.** a second finding, as a bullet\n"), "A3"),
            (ASTRA.replace("## Not checked\n", "## Not checked\n- **A3.** a finding here\n"), "A3"),
            (ASTRA.replace("## Findings\n", ""), "## Findings"),
            (ASTRA.replace("```\n- Fix", "- Fix"), "fence"),
            (NONE.replace("None.", "- **A1.** it drops a file"), "A1"),
            (ASTRA.replace("## Findings\n", "## Findings\n- **A3.** A bullet, not a heading\n"), "A3"),
            ("```markdown\n" + ASTRA.replace("```", "~~~") + "```\n", "## Findings"),
        ):
            with self.assertRaises(merge.Unreadable, msg=bad) as e:
                self.build(astra=bad)
            self.assertIn(said, str(e.exception))
            self.assertIn(NAMES[0], str(e.exception))

    def test_a_bullet_that_mentions_a_finding_of_the_record_is_part_of_the_text(self):
        text, mapping = self.build(astra=ASTRA.replace("and AC2\n", "and AC2\n- **A1** is the cause\n"))
        new = {v["id"]: k for k, v in mapping["ids"].items()}
        self.assertIn(f"- **{new['A1']}** is the cause", text)

    def test_the_reason_a_record_is_refused_holds_no_terminal_control_character(self):
        with self.assertRaises(merge.Unreadable) as e:
            self.build(astra=ASTRA.replace("### A2. ", "### A2 \x1b[2J"))
        self.assertNotIn("\x1b", str(e.exception))

    def test_every_reviewers_letter_makes_an_id(self):
        for reviewer in lineup.REVIEWERS.values():
            self.assertTrue(merge.SOME_ID.search(f"see {reviewer.letter}1"))

    def test_a_finding_under_another_section_is_kept_and_plain_notes_there_are_not(self):
        late = ASTRA.replace("## Not checked\n", "## Not checked\n### Tests\nA1 was not run.\n### A3. Late\n- Fix: x\n")
        text, mapping = self.build(astra=late)
        self.assertEqual(len(mapping["ids"]), 4)
        self.assertIn("Late", text)
        self.assertNotIn("was not run", text)

    def test_a_list_and_its_map_hold_against_their_records_and_an_altered_one_does_not(self):
        records = dict(zip(NAMES, (ASTRA, GEMINI)))
        text, mapping = merge.build(records)
        self.assertIsNone(merge.differs(records, text, mapping))
        first = next(iter(mapping["ids"]))
        lost = {**mapping, "ids": {k: v for k, v in mapping["ids"].items() if k != first}}
        twice = {**mapping, "ids": {**mapping["ids"], first: list(mapping["ids"].values())[1]}}
        for t, m in ((text.replace("drops", "keeps"), mapping), (text, lost), (text, twice), (text, {}), (text, []),
                     (text, {**mapping, "ids": {k: "A1" for k in mapping["ids"]}})):
            self.assertIsNotNone(merge.differs(records, t, m))


class MergeCommandTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        for name, text in zip(NAMES, (ASTRA, GEMINI)):
            self.write(name, text)
            self.write(name[:-3] + "-request.md", header(name))
        self.paths = [os.path.join(self.dir, n) for n in NAMES]

    def write(self, name, text):
        with open(os.path.join(self.dir, name), "w") as f:
            f.write(text)

    def test_it_writes_the_list_and_the_map_beside_the_records(self):
        self.assertEqual(merge.main([*self.paths, "--author", "anthropic"]), 0)
        with open(os.path.join(self.dir, "BUILD-5-gemini-rule-findings.md")) as f:
            text = f.read()
        with open(os.path.join(self.dir, "BUILD-5-gemini-rule-map.json")) as f:
            mapping = json.load(f)
        self.assertIsNone(merge.differs(dict(zip(NAMES, (ASTRA, GEMINI))), text, mapping))
        self.assertEqual(merge.main([*self.paths, "--author", "anthropic"]), 2)  # never over an earlier list
        self.assertEqual(merge.main([*self.paths, "--author", "anthropic", "--retry", "1"]), 0)
        self.assertIn("BUILD-5-gemini-rule-retry-1-findings.md", os.listdir(self.dir))

    def test_it_refuses_records_outside_the_authors_row_or_of_another_author(self):
        self.assertEqual(merge.main([*self.paths, "--author", "openai"]), 2)
        self.assertEqual(merge.main([self.paths[0], self.paths[0], "--author", "anthropic"]), 2)
        self.write("BUILD-5-astra-find-request.md", header(NAMES[0], author="human"))
        self.assertEqual(merge.main([*self.paths, "--author", "anthropic"]), 2)
        os.remove(os.path.join(self.dir, "BUILD-5-astra-find-request.md"))
        self.assertEqual(merge.main([*self.paths, "--author", "anthropic"]), 2)
        self.assertFalse([n for n in os.listdir(self.dir) if "rule" in n])


if __name__ == "__main__":
    unittest.main()
