"""Tests for the lineup: who reviews a change, by the maker of the model that wrote it."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "alien-review", "scripts"))
from alien_review import lineup  # noqa: E402

# The policy's table, written out here so that a change to either copy alone fails.
TABLE = {
    "openai": (("gemini", "fable"), "fable", "gemini"),
    "google": (("astra", "fable"), "fable", "astra"),
    "anthropic": (("astra", "gemini"), "gemini", "astra"),
    "human": (("astra", "gemini"), "fable", "astra"),
}


class LineupTest(unittest.TestCase):
    def test_each_author_has_its_row(self):
        self.assertEqual(sorted(lineup.AUTHORS), sorted(TABLE))
        for author, (finders, referee, last) in TABLE.items():
            name, row = lineup.lineup([author])
            self.assertEqual((name, row.finders, row.referee, row.last), (author, finders, referee, last))

    def test_no_reviewer_shares_the_authors_maker(self):
        for author in TABLE:
            _, row = lineup.lineup([author])
            for _, reviewer in row.passes():
                self.assertNotEqual(lineup.REVIEWERS[reviewer].maker, author)

    def test_a_row_has_four_passes_with_two_makers_finding_and_two_judging(self):
        for author in TABLE:
            _, row = lineup.lineup([author])
            self.assertEqual([p for p, _ in row.passes()], ["find", "find", "rule", "last"])
            self.assertEqual(len({lineup.REVIEWERS[r].maker for r in row.finders}), 2)
            self.assertNotEqual(lineup.REVIEWERS[row.referee].maker, lineup.REVIEWERS[row.last].maker)

    def test_a_human_beside_a_maker_counts_as_that_maker(self):
        self.assertEqual(lineup.lineup(["human", "google"])[0], "google")
        self.assertEqual(lineup.lineup(["google", "google"])[0], "google")

    def test_two_makers_no_author_and_an_unknown_one_have_no_lineup(self):
        for authors, said in ((["openai", "anthropic"], "anthropic and openai"), ([], "no author"),
                              (["mistral"], "mistral"), (["openai", "human", "google"], "google and openai")):
            with self.assertRaises(lineup.NoLineup) as e:
                lineup.lineup(authors)
            self.assertIn(said, str(e.exception))

    def test_what_each_pass_rules_on(self):
        _, row = lineup.lineup(["anthropic"])
        self.assertEqual(row.needs("find"), [])
        self.assertEqual(row.needs("rule"), ["astra-find", "gemini-find"])
        self.assertEqual(row.needs("last"), ["gemini-rule"])

    def test_each_reviewers_ids_have_a_letter_of_their_own(self):
        self.assertEqual({n: r.letter for n, r in lineup.REVIEWERS.items()}, {"astra": "A", "gemini": "G", "fable": "F"})


if __name__ == "__main__":
    unittest.main()
