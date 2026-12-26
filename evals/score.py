"""Facts about one outcome, weighed against a bar. The weights are the design's, and are estimates.

Points add, so each is a factor. `unknown` spans every value a fact could have, and an unproven
finding has no low end, because there may be nothing there.
"""
LOSS = {"cosmetic": 0, "nuisance": 2, "redo": 4, "down": 6, "permanent": 8}
OFTEN = {"always": 0, "common": -1, "sometimes": -2, "rare": -3, "contrived": -5}
NOTICE = {"at_once": 0, "later": 1, "silent": 2}
IMPORTANCE = {"core": 0, "supporting": 1, "extra": 2}
BAR, CLOSE = 4, 1
NOTHING = float("-inf")

FACTS = {
    "loss": {"cosmetic": "looks or reads worse; nobody does anything differently",
             "nuisance": "someone is slowed, or works around it on the spot",
             "redo": "a wrong or missing result, or work to do again; it can be put right",
             "down": "something people rely on does not work until it is repaired",
             "permanent": "cannot be undone: data gone for good, a secret or private data exposed, a person harmed"},
    "often": {"always": "every use of the affected part", "common": "many ordinary uses",
              "sometimes": "now and then in ordinary use", "rare": "needs one unusual condition",
              "contrived": "needs several unusual conditions together", "unknown": "you cannot tell"},
    "notice": {"at_once": "the person affected sees it when it happens", "later": "it comes to light by itself afterwards",
               "silent": "nothing shows it unless someone goes looking", "unknown": "you cannot tell"},
    "shown": {"yes": "reproduced, measured, seen, or traced in the code",
              "no": "suspected; the path to the failure is not established"},
    "product": {"core": "the change is to something the product exists to do",
                "supporting": "the change helps that, and the product works without it", "extra": "nice to have"},
    "part": {"core": "what the failure harms is what this change is for, or something more important than the change",
             "supporting": "it harms something that helps the change do its job",
             "extra": "it harms only a detail of the change"},
}
MARKS = ("S", "L", "D")


def harm(facts):
    """The low and the high end of the harm."""
    often = OFTEN.values() if facts["often"] == "unknown" else [OFTEN[facts["often"]]]
    notice = NOTICE.values() if facts["notice"] == "unknown" else [NOTICE[facts["notice"]]]
    loss = LOSS[facts["loss"]]
    low = loss + min(often) + min(notice) if facts["shown"] == "yes" else NOTHING
    return low, loss + max(often) + max(notice)


def bar(facts):
    return BAR + IMPORTANCE[facts["product"]] + IMPORTANCE[facts["part"]]


def action(facts):
    """fix, investigate, close or note. Permanent harm is never close or noted."""
    if facts["loss"] == "permanent":
        return "fix" if facts["shown"] == "yes" else "investigate"
    (low, high), at = harm(facts), bar(facts)
    if low >= at:
        return "fix"
    if high >= at:
        return "investigate"
    return "close" if high >= at - CLOSE else "note"


def marks_action(marks):
    """What today's rule does with three marks: a blocker or 27 and more is a fix."""
    product = marks["S"] * marks["L"] * marks["D"]
    return "fix" if product >= 27 or marks["S"] == 5 and marks["L"] >= 2 else "note"


def bad_facts(facts):
    """Why these are not an answer to every question in its own words; None where they are."""
    if not isinstance(facts, dict):
        return "not an object"
    return next((f"{k}: {facts.get(k)!r}" for k, words in FACTS.items()
                 if not isinstance(facts.get(k), str) or facts[k] not in words), None)


def bad_marks(marks):
    if not isinstance(marks, dict):
        return "not an object"
    return next((f"{k}: {marks.get(k)!r}" for k in MARKS if type(marks.get(k)) is not int or not 1 <= marks[k] <= 5), None)
