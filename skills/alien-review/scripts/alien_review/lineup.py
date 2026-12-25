"""Who reviews a change, by the maker of the model that wrote it.

No maker reviews its own work, so the author decides the lineup and the coordinator never picks
one. The runner and the checker both read it here. This file changes only by pull request, and a
change to a row or to what makes an author takes a new POLICY number.
"""
from collections import namedtuple

POLICY = "1"

# A reviewer's maker, its model (Gemini's also names the effort), and the letter its findings' ids take.
Reviewer = namedtuple("Reviewer", "maker model letter")
REVIEWERS = {
    "astra": Reviewer("openai", "gpt-6-astra", "A"),
    "gemini": Reviewer("google", "gemini-4-neon", "G"),
    "fable": Reviewer("anthropic", "claude-fable-5-2", "F"),
}


class NoLineup(Exception):
    """The declared authors leave no lineup, so there is no review."""


class Lineup(namedtuple("Lineup", "finders referee last")):
    __slots__ = ()

    def passes(self):
        return [("find", f) for f in self.finders] + [("rule", self.referee), ("last", self.last)]

    def needs(self, pass_):
        """The records a pass is given, by reviewer and pass, once each."""
        return {"find": [], "rule": sorted(f"{f}-find" for f in self.finders), "last": [f"{self.referee}-rule"]}[pass_]


LINEUPS = {
    "openai": Lineup(("gemini", "fable"), "fable", "gemini"),
    "google": Lineup(("astra", "fable"), "fable", "astra"),
    "anthropic": Lineup(("astra", "gemini"), "gemini", "astra"),
    "human": Lineup(("astra", "gemini"), "fable", "astra"),  # no model wrote any of the change
}
AUTHORS = tuple(LINEUPS)


def lineup(authors):
    """The one author the declared ones come to, and its lineup. A human beside a maker leaves the maker."""
    unknown = sorted(set(authors) - set(LINEUPS))
    if unknown:
        raise NoLineup(f"no lineup for the author {', '.join(unknown)}: the authors are {', '.join(AUTHORS)}")
    makers = sorted(set(authors) - {"human"})
    if len(makers) > 1:
        raise NoLineup(f"{' and '.join(makers)} wrote this change, which leaves too few makers to review it")
    if not authors:
        raise NoLineup("no author is declared: ask the owner who wrote the change")
    author = makers[0] if makers else "human"
    return author, LINEUPS[author]
