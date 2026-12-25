"""Compute the 5-cell council verdict from referee rulings.

Reads one directory of `*-ruling.md` and `*-review.md` files for a
council run and prints the deterministic 5-cell verdict vector in value order:
`[effective, secure, human-first, minimal, efficient]`, where each cell is:
  0 = reviewed and clear (no upheld items)
  1 = caveat (upheld item with S*L*D < 27, not a blocker)
  2 = fix required (blocker: S == 5 and L >= 2; or fixed: S*L*D >= 27)

A ruling that marks a fix as removing or simplifying only, with no change of behaviour, states
`removes_only refs=<n>`, the count of references to what is removed. It is held to that form and
changes no cell.

Refuses (exit 1) if any of the 5 grounds was not reviewed, if any ruling/review file contains
neither a recognised ruling item nor an explicit `No findings.` line, if an upheld item lacks
valid S/L/D scores (integers 1..5), if a `removes_only` lacks its `refs=<n>` or the count is not
a whole number, or if a line starts as a ruling item and is not one in form: a finding is never
skipped for how it is written.

A council's folder (`score_dir`) is held to more: the three sliced grounds cover the same slices,
`1..n` with none missing, and a ruling rules every item its review raised. Told the change by a
caller, it is held to the change too: the slices are as many as the reviewed commits make, so a
last slice dropped by all three grounds is missed; a light council stands only for a change that
is prose only; and a `Commit:` a review or a ruling carries is the commit reviewed. `verdict.txt`
there states the vector and the commit reviewed (`read_stated`), so a caller can score the folder
again and hold a log to both: the vector is proven, not typed.
What stays the reviewers' word: the findings themselves, and their S/L/D scores.
"""
import argparse
import os
import re
import sys

GROUNDS = ("effective", "secure", "human-first", "minimal", "efficient")
GROUND_BY_PREFIX = {"E": "effective", "S": "secure", "H": "human-first", "M": "minimal", "F": "efficient"}
# Accepts both the template format (`- **E1 — UPHELD** — S=5 L=3 D=3 — reason`) and compact
# colon/hyphen/pipe formats (`- E1: UPHELD S=5 L=3 D=3`).
ITEM_RE = re.compile(
    r"^\s*(?:[-*]\s*)?(?:\*\*)?([ESHMF](?:[0-9]+\.)?[0-9]+)(?:\*\*)?\s*[:\-–—|]\s*(UPHELD|DISMISSED)(?:\*\*)?\b(.*)$",
    re.IGNORECASE,
)
GROUND_HDR = re.compile(r"^\s*(?:#+\s*)?(?:ground|value)\s*:\s*([a-z-]+)\s*$", re.IGNORECASE)
SLD_RE = re.compile(r"^(?:\s*[-–—|]\s*)?\s*S=([1-5])\s+L=([1-5])\s+D=([1-5])\b(?P<marker>\s+removes_only\s+refs=(?:0|[1-9][0-9]*)(?=\s|\*\*|$))?", re.I)
EXTRA_SCORE = re.compile(r"\b(?:[SLD]\s*[=:]|removes_only\b|refs\s*[=:])", re.I)
# The marker straight after the scores, and whether a count of some form follows it.
MARKER = re.compile(r"\s+removes_only\b(?P<count>\W*refs\b)?", re.I)
# A list item that opens with an item's id: a ruling item, whatever follows.
ITEM_START = re.compile(r"^\s*[-*]\s*(?:\*\*)?[ESHMF](?:[0-9]+\.)?[0-9]+\b", re.IGNORECASE)
# An item as a review raises it (`### E1. [severity: ...] ...`).
REVIEW_ITEM = re.compile(r"^#{2,4}\s+([ESHMF](?:[0-9]+\.)?[0-9]+)\b", re.IGNORECASE | re.MULTILINE)
SLICED = ("secure", "minimal", "efficient")
SLICE_FILE = re.compile(r"^(secure|minimal|efficient)-s([1-9][0-9]*)-(?:ruling|review)\.md$")
VERDICT_FILE = "verdict.txt"
COMMIT_HDR = re.compile(r"^>.*\bCommit:\s*`?([0-9a-fA-F]{7,40})\b", re.MULTILINE)
SCORED = ("-ruling.md", "-review.md")
NO_FINDINGS_RE = re.compile(r"^\s*(?:[-*]\s*)?no\s+findings\.?\s*$", re.IGNORECASE)


class VerdictError(Exception):
    """Rulings are incomplete or malformed and cannot be scored."""


def item_cell(s, l, d):
    """Rate one upheld finding: 2 (blocker, or >=27), else 1 (caveat)."""
    if (s == 5 and l >= 2) or (s * l * d >= 27):
        return 2
    return 1


def infer_ground_from_name(path):
    base = os.path.basename(path).lower()
    for ground in GROUNDS:
        if base.startswith(ground):
            return ground
    return None


def is_light_file(path):
    return os.path.basename(path).lower().startswith("light-")


def upheld_cell(scores, path, lineno, item_id):
    """Validate an upheld item's scores and removal marker, and rate it."""
    sld = SLD_RE.match(scores)
    # The marker follows the scores, but not as `removes_only refs=<n>`: its count is missing
    # or out of form. Say which, before the general refusal below, so the referee who
    # rewrites the line knows what to change.
    broken = sld and not sld["marker"] and MARKER.match(scores, sld.end())
    if broken:
        how = ("the count is not in form: write `removes_only refs=<n>`, n a whole number, 0 or more"
               if broken["count"] else "removes_only without refs=<n>")
        raise VerdictError(f"{path}:{lineno}: UPHELD item {item_id}: {how}")
    if not sld or EXTRA_SCORE.search(scores[sld.end():]):
        raise VerdictError(f"{path}:{lineno}: UPHELD item {item_id} missing valid S/L/D scores (1-5)")
    s, l, d = int(sld.group(1)), int(sld.group(2)), int(sld.group(3))
    return item_cell(s, l, d)


def parse_text(text, path="<input>"):
    """Validate the evidence and score each ground in this file."""
    reviewed = set()
    cells = {g: 0 for g in GROUNDS}
    current = infer_ground_from_name(path)
    sliced = SLICE_FILE.fullmatch(os.path.basename(path))
    seen = set()
    light = is_light_file(path)
    for lineno, raw in enumerate(text.splitlines(), 1):
        hdr = GROUND_HDR.match(raw)
        if hdr and hdr.group(1).lower() in GROUNDS:
            if not light and current != hdr.group(1).lower():
                raise VerdictError(f"{path}: wrong ground header")
            continue
        if NO_FINDINGS_RE.match(raw):
            if seen:
                raise VerdictError(f"{path}: contradictory results")
            reviewed.add(current)
            continue
        m = ITEM_RE.match(raw)
        if not m:
            if ITEM_START.match(raw):
                raise VerdictError(f"{path}:{lineno}: a ruling item that is not UPHELD or DISMISSED in the ruling's form")
            continue
        item_id, status, rest = m.group(1).upper(), m.group(2).upper(), m.group(3)
        ground = GROUND_BY_PREFIX[item_id[0]]
        if item_id in seen or (reviewed and not seen):
            raise VerdictError(f"{path}: duplicate or contradictory ruling")
        if not light and (ground != current or (sliced and not item_id[1:].startswith(sliced[2]+"."))):
            raise VerdictError(f"{path}: {item_id} belongs to another ground or slice")
        seen.add(item_id)
        reviewed.add(ground)
        if status != "UPHELD":
            continue
        scores = rest.strip().removeprefix("**")
        cell = upheld_cell(scores, path, lineno, item_id)
        if cell > cells[ground]:
            cells[ground] = cell
    if not reviewed:
        raise VerdictError(f"{path}: no recognised ruling item or 'No findings.' line")
    if light:
        reviewed.update(GROUNDS)  # one reviewer held all five values: a ground it names no item of is clear
    return reviewed, cells


def score_files(paths):
    """Score ruling files; raises VerdictError if any of the 5 grounds is missing."""
    reviewed = set()
    cells = {g: 0 for g in GROUNDS}
    for path in sorted(paths):
        with open(path, encoding="utf-8") as f:
            r, c = parse_text(f.read(), path)
        reviewed |= r
        for g in GROUNDS:
            if c[g] > cells[g]:
                cells[g] = c[g]
    missing = [g for g in GROUNDS if g not in reviewed]
    if missing:
        raise VerdictError(f"missing ground(s): {', '.join(missing)}")
    return [cells[g] for g in GROUNDS]


def collect_paths(inputs):
    paths = []
    for item in inputs:
        if os.path.isdir(item):
            names = sorted(os.listdir(item))
            # Prefer *-ruling.md when present for a ground/slice; keep *-review.md only when no
            # corresponding *-ruling.md exists (i.e. a "No findings." review that skipped referee).
            ruling_prefixes = {n.removesuffix("-ruling.md") for n in names if n.endswith("-ruling.md")}
            for name in names:
                if name.startswith("comment-"):
                    continue
                if name.endswith("-ruling.md"):
                    paths.append(os.path.join(item, name))
                elif name.endswith("-review.md") and name.removesuffix("-review.md") not in ruling_prefixes:
                    paths.append(os.path.join(item, name))
        else:
            paths.append(item)
    return paths


def check_slices(names, allowed=None):
    """The sliced grounds cover the same slices, `1..n`: a slice one ground ruled and another did
    not, or a gap in the numbers, is a review that did not finish. With `allowed`, the expected
    number of slices, n must match it."""
    slices = {g: set() for g in SLICED}
    for name in names:
        m = SLICE_FILE.fullmatch(name)
        if m:
            if len(m[2]) > 9:
                raise VerdictError("oversized slice number")
            slices[m[1]].add(int(m[2]))
    wanted = set().union(*slices.values())
    if wanted:
        if len(wanted) != max(wanted):
            raise VerdictError(f"the slices are not 1..{max(wanted)}: {sorted(wanted)}")
        for ground in SLICED:
            if slices[ground] != wanted:
                raise VerdictError(f"{ground}: slice(s) {sorted(wanted - slices[ground])} have no ruling or review")
    if allowed is not None and len(wanted) != allowed:
        raise VerdictError(f"the council reviewed {len(wanted)} slice(s), and the change has {allowed} slices")


def check_coverage(folder, names):
    """Match the findings for each review to that slice's rulings."""
    files = set(names)
    for name in files:
        if not name.endswith("-review.md"):
            continue
        with open(os.path.join(folder, name), encoding="utf-8") as f:
            review = f.read()
        raised = [item.upper() for item in REVIEW_ITEM.findall(review)]
        ruling = name.removesuffix("-review.md") + "-ruling.md"
        clear = any(NO_FINDINGS_RE.fullmatch(line) for line in review.splitlines())
        if clear and raised or len(raised) != len(set(raised)):
            raise VerdictError(f"{name}: ambiguous review")
        if ruling not in files:
            if raised or not clear or any(ITEM_RE.match(line) for line in review.splitlines()):
                raise VerdictError(f"{name}: missing ruling")
            continue
        with open(os.path.join(folder, ruling), encoding="utf-8") as f:
            ruled = {m[1].upper() for m in map(ITEM_RE.match, f.read().splitlines()) if m}
        missing = set(raised) - ruled
        if missing:
            raise VerdictError(f"{name}: no ruling on {', '.join(sorted(missing))}, which its review raised")
        if ruled - set(raised) or not raised and not clear:
            raise VerdictError(f"{name}: review and ruling disagree")


def score_dir(folder, slices=None, prose_only=None, commit=None):
    """Score one council's folder, held to its slices and to its reviews' items; and, where the
    caller knows the change, to it: `slices`, the counts of slices its commits can make;
    `prose_only`, whether a light council may stand for it; `commit`, the commit reviewed."""
    names = sorted(os.listdir(folder))
    for name in names:
        if os.path.islink(os.path.join(folder, name)):
            raise VerdictError(f"{name}: a link, not a record")
    scored = [name for name in names if name.lower().endswith(SCORED)]
    for name in scored:
        if not re.fullmatch(r"(?:light|effective|human-first|(?:secure|minimal|efficient)(?:-s[1-9][0-9]*)?)-(?:review|ruling)\.md", name):
            raise VerdictError(f"{name}: noncanonical record name")
        if slices is not None and infer_ground_from_name(name) in SLICED and not SLICE_FILE.fullmatch(name):
            raise VerdictError(f"{name}: missing slice number")
    if any(is_light_file(name) for name in scored):
        if prose_only is False:
            raise VerdictError("a light council, on a change that is not prose only")
        if not all(is_light_file(name) for name in scored):
            raise VerdictError("a light council's folder holds a full council's files too")
    else:
        check_slices(names, slices)
    check_coverage(folder, scored)
    paths = collect_paths([folder])
    if not paths:
        raise VerdictError("no ruling files found")
    # Every review and ruling, a review its ruling stands in for too: only the ruling is scored,
    # and a stale review beside it would still be another commit's.
    for name in scored if commit else ():
        with open(os.path.join(folder, name), encoding="utf-8") as f:
            named = COMMIT_HDR.findall(f.read())
        if commit and any(not commit.startswith(sha.lower()) for sha in named):
            raise VerdictError(f"{name}: its Commit: is not the commit reviewed, {commit}")
    return score_files(paths)


def read_stated(folder):
    """What the folder's `verdict.txt` states: the vector on its first line, `commit <full sha>`
    on its second, and on a third, for a focused second run only, `focused`.
    Returns ((vector, sha), focused)."""
    path = os.path.join(folder, VERDICT_FILE)
    if os.path.islink(path) or not os.path.isfile(path):
        raise VerdictError(f"no {VERDICT_FILE}")
    with open(path, encoding="utf-8") as f:
        lines = f.read().splitlines()
    m = re.fullmatch(r"commit ([0-9a-f]{40})", lines[1].strip()) if len(lines) >= 2 else None
    if not m:
        raise VerdictError(f"{VERDICT_FILE} is not a vector, then `commit <full sha>`")
    rest = [line.strip() for line in lines[2:] if line.strip()]
    if rest not in ([], ["focused"]):
        raise VerdictError(f"{VERDICT_FILE} holds more than a vector, a commit and `focused`")
    return (lines[0].strip(), m.group(1)), bool(rest)


def format_verdict(vector):
    return "[" + ",".join(str(x) for x in vector) + "]"


def main(argv=None):
    parser = argparse.ArgumentParser(prog="council-verdict")
    parser.add_argument("folder", help="One council directory")
    args = parser.parse_args(argv)
    try:
        print(format_verdict(score_dir(args.folder)))
    except (VerdictError, OSError) as err:
        print(f"REFUSED: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
