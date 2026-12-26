"""`alien-review --check <last say> --author <maker>`: checks an alien review's records against the grammar.

The grammar is the one the briefs in `../../briefs/` give. The last say's request, beside it as
`<last say>-request.md` with `.md` dropped first, names the step, the commit, the ruling (`rule:`)
and the merged list it ruled on (`list:`), whose map leads back to the finders' records. The caller
says who wrote the change; every record must be from that author's lineup. The referee's rulings
stand unless the last say amends them; the last say's lines replace the ones they amend. It checks
the records' form, not whether the steps happened.
"""
import argparse
import json
import os
import re
import sys

from . import lineup, merge, records

ALLOWED = {"PLAN-2": {"PLAN-1", "PLAN-3"}, "BUILD-5": {"BUILD-1", "PLAN-1", "SHIP-1"}}
FORWARD = {"PLAN-3", "SHIP-1"}

ID = r"N[0-9]+"  # the merged list's
STARTS_RULING = re.compile(r"^- \*\*")
# A note's head is a label and a colon: `- **Checked:**`, `- **Re-checked AC2:**`.
NOTE = re.compile(r"^- \*\*[A-Za-z][^*:]*:\*\*")
# A finding id, in either case, so a slipped `n2.` makes a bullet a ruling, held to the grammar.
NAMES_ID = re.compile(r"(?<![A-Za-z0-9])[Nn][0-9]+(?![A-Za-z0-9])")
UPHELD = re.compile(
    rf"^- \*\*({ID})\. UPHELD\.\*\* S([1-5]) L([1-5]) D([1-5]) = ([0-9]+), (blocker|fixed|caveat)\.(?: |$)"
)
DISMISSED = re.compile(rf"^- \*\*({ID})\. DISMISSED\.\*\*(?: |$)")
DUPLICATE = re.compile(rf"^- \*\*({ID})\. DUPLICATE of ({ID})\.\*\*(?: |$)")
AMENDED_SOLUTION = re.compile(rf"^- \*\*({ID})\.\*\*\s*$")

class Ruling:
    def __init__(self, ident, kind, scores=None, disposition=None, of=None):
        self.ident, self.kind, self.scores, self.disposition, self.of = ident, kind, scores, disposition, of
        self.solution = None  # "solution" or "open"
        self.solution_rejected = False


def solution_of(block):
    """The indented lines under a ruling: "solution", "open" or None."""
    for line in block:
        text = line.strip()
        if text.startswith("Solution:"):
            return "solution"
        if text.startswith("OPEN:"):
            return "open"
    return None


def is_note(line):
    return bool(NOTE.match(line)) and not NAMES_ID.search(line)


def rulings(lines, flags, where, amending=False, skip_notes=False):
    """Parses ruling lines, each with the indented block under it. A rule: record skips its
    notes; in the last say every bullet is held to the grammar, so a slipped id is flagged."""
    out = []
    for i, line in enumerate(lines):
        if not STARTS_RULING.match(line) or (skip_notes and is_note(line)):
            continue
        block = []
        for nxt in lines[i + 1:]:
            if nxt.startswith((" ", "\t")) and nxt.strip():
                block.append(nxt)
            else:
                break
        if m := UPHELD.match(line):
            r = Ruling(m.group(1), "upheld", tuple(int(m.group(k)) for k in (2, 3, 4, 5)), m.group(6))
        elif m := DISMISSED.match(line):
            r = Ruling(m.group(1), "dismissed")
        elif m := DUPLICATE.match(line):
            r = Ruling(m.group(1), "duplicate", of=m.group(2))
        elif amending and (m := AMENDED_SOLUTION.match(line)):
            r = Ruling(m.group(1), "solution")
        else:
            flags.append(f"{where}: a line outside the grammar: {line.strip()}")
            continue
        r.solution = solution_of(block)
        out.append(r)
    return out


def check_scores(r, flags):
    s, l, d, score = r.scores
    product = s * l * d
    if score != product:
        flags.append(f"{r.ident}: {score} is not {s} x {l} x {d}")
    blocker = s == 5 and l >= 2
    if blocker and r.disposition != "blocker":
        flags.append(f"{r.ident}: S5 L{l} is a blocker, not {r.disposition}")
    if r.disposition == "blocker" and not blocker:
        flags.append(f"{r.ident}: a blocker needs S5 and L2 or more")
    # A blocker classed fixed or caveat is told above that it is a blocker, and only that.
    if r.disposition == "caveat" and product >= 27 and not blocker:
        flags.append(f"{r.ident}: 27 or more is fixed, not a caveat ({product})")
    if r.disposition == "fixed" and product < 27 and not blocker:
        flags.append(f"{r.ident}: under 27 is a caveat, not fixed ({product})")


def check(last_say, author, row):
    return inspect(last_say, author, row)[0]


def inspect(last_say, author, row):
    """The records' flags, and the last say's GOTO and head; both None where it has no verdict."""
    flags = []
    folder = os.path.dirname(os.path.abspath(last_say))
    try:
        fields = records.request_fields(last_say)
    except OSError as e:
        return [f"the last say's request is missing: {e.filename}"], None, None
    if said := records.policy_flag(fields, author):
        return [records.clean(f"the last say's request: {said}")], None, None
    if not request_shape(fields, row, flags):
        return [records.clean(f) for f in flags], None, None
    ruling = os.path.join(folder, fields["rule"][0])
    found = merged_ids(ruling, fields["step"], author, row, flags)
    final = referee_rulings(ruling, author, fields, flags)
    by_referee = {k: (v.disposition, v.solution) for k, v in final.items()}
    say = records.read(last_say).splitlines()
    verdict_at = next((i for i, line in enumerate(say) if line.strip() == "## Verdict"), None)
    amend(final, say[:verdict_at] if verdict_at is not None else say, flags)
    cross_check(found, final, flags)
    goto, head = verdict(say, verdict_at, flags)
    if goto is not None:
        check_verdict(fields, final, by_referee, goto, head, flags)
    return [records.clean(f) for f in flags], goto, head


def request_shape(fields, row, flags):
    step = fields.get("step")
    if step not in ALLOWED:
        flags.append(f"the request names no step the alien review has: {step}")
    if fields.get("pass") != "last" or fields.get("reviewer") != row.last:
        flags.append(f"the request is not the last say's (pass last, reviewer {row.last})")
    for name in fields["rule"]:
        if [records.record_kind(name, step)] != row.needs("last"):
            flags.append(f"rule: {name} is not a record of this step's {row.referee}-rule")
    if len(fields["rule"]) != 1 or fields["list"] != [records.beside(name, "findings.md") for name in fields["rule"]]:
        flags.append("the request does not name one ruling and its merged list")
    if fields["find"]:
        flags.append(f"the last say's request names find: {', '.join(fields['find'])}")
    if said := records.work_flag(fields, None, None):
        flags.append(f"the last say's request: {said}")
    return not flags


def merged_ids(ruling, step, author, row, flags):
    """The ids of the merged list, held to its map and to the finders' records that the map names, which
    are of the ruling's own commit and base."""
    list_path, map_path = merge.paths(ruling)
    folder = os.path.dirname(ruling)
    try:
        text, mapping = records.read(list_path), json.loads(records.read(map_path))
        names = mapping["records"] if isinstance(mapping, dict) else []
        kinds = [records.record_kind(str(name), step) for name in names]
        if sorted(map(str, kinds)) != row.needs("rule"):
            flags.append(f"the merged list's map does not name this step's {' and '.join(row.needs('rule'))}")
        else:
            work = records.work(ruling)
            flags += [f for name in names if (f := records.origin_flag(os.path.join(folder, name), author, *work))]
            said = merge.differs({name: records.read(os.path.join(folder, name)) for name in names}, text, mapping)
            if said:
                flags.append(f"the merged list: {said}")
        return merge.listed(text)
    except OSError as e:
        flags.append(f"a file of the merged list is missing: {os.path.basename(str(e.filename))}")
    except merge.Unreadable as e:
        flags.append(str(e))
    except (ValueError, KeyError, TypeError):
        flags.append("the merged list's map is not one a merge writes")
    return []


def referee_rulings(ruling, author, fields, flags):
    """The referee's rulings, held to the last say's base and, but for an amended plan, its commit."""
    commit = fields["commit"] if fields["step"] == "BUILD-5" else None
    final = {}
    try:
        for r in rulings(records.read(ruling).splitlines(), flags, os.path.basename(ruling), skip_notes=True):
            final[r.ident] = r
    except OSError:
        flags.append(f"the referee's record the request names is missing: {os.path.basename(ruling)}")
    else:
        if said := records.origin_flag(ruling, author, commit, fields["base"]):
            flags.append(said)
    return final


def amend(final, body, flags):
    """The last say's lines replace the rulings and solutions they amend."""
    for r in rulings(body, flags, "the last say", amending=True):
        if r.kind == "solution":
            if r.ident not in final:
                flags.append(f"{r.ident}: the last say amends a solution no ruling has")
                continue
            final[r.ident].solution = r.solution
            final[r.ident].solution_rejected = True
        else:
            if r.kind == "upheld" and r.solution is None and r.ident in final:
                r.solution = final[r.ident].solution  # re-scored: the referee's solution carries forward
            else:
                r.solution_rejected = r.kind == "upheld"
            final[r.ident] = r


def cross_check(found, final, flags):
    for ident in found:
        if ident not in final:
            flags.append(f"{ident}: no ruling")
    for ident, r in final.items():
        if ident not in found:
            flags.append(f"{ident}: a ruling for a finding no finder made")
        if r.kind == "duplicate" and r.of not in found:
            flags.append(f"{ident}: a duplicate of {r.of}, which no finder made")
        if r.kind == "duplicate" and leads_back(ident, final):
            flags.append(f"{ident}: its duplicates lead back to themselves, so none has a ruling of its own")
        if r.kind == "upheld":
            check_scores(r, flags)
            if r.disposition in ("blocker", "fixed") and r.solution is None:
                flags.append(f"{ident}: upheld {r.disposition} with no Solution: or OPEN:")


def leads_back(ident, final):
    """Whether following a duplicate to what it is a duplicate of never reaches another ruling."""
    seen = set()
    while ident in final and final[ident].kind == "duplicate":
        if ident in seen:
            return True
        seen.add(ident)
        ident = final[ident].of
    return False


def check_verdict(fields, final, by_referee, goto, head, flags):
    step = fields["step"]
    if goto not in ALLOWED[step]:
        flags.append(f"GOTO {goto} is not allowed at {step}")
    if head is None:
        flags.append("the verdict has no head")
    elif head != fields.get("commit"):
        flags.append(f"head {head} is not the request's commit, {fields.get('commit')}")
    for ident, r in final.items():
        if r.solution == "open" and r.disposition in ("blocker", "fixed") and goto != "PLAN-1":
            flags.append(f"{ident}: OPEN needs GOTO PLAN-1, not GOTO {goto}")
        if goto in FORWARD and standing(step, r, by_referee.get(ident)):
            flags.append(f"{ident}: GOTO {goto} goes forward over a standing {r.disposition} finding")


def standing(step, r, ruled):
    """A finally upheld blocker or fixed finding that still stands at this step."""
    if r.kind != "upheld" or r.disposition not in ("blocker", "fixed"):
        return False
    if step == "BUILD-5":
        return True
    # At PLAN-2 the plan's author applied the referee's solutions before the last say read the head.
    applied = ruled and ruled[0] in ("blocker", "fixed") and ruled[1] == "solution"
    return not (applied and not r.solution_rejected)


def verdict(say, verdict_at, flags):
    if verdict_at is None:
        flags.append("the last say has no ## Verdict, so no GOTO")
        return None, None
    after = [line.strip() for line in say[verdict_at + 1:] if line.strip()]
    if not after or not (m := re.fullmatch(r"GOTO ([A-Z]+-[0-9])", after[0])):
        flags.append("the verdict has no GOTO on its first line")
        return None, None
    head = None
    if len(after) > 1 and (h := re.fullmatch(r"head ([0-9a-f]{40})", after[1])):
        head = h.group(1)
    return m.group(1), head


def main(argv):
    p = argparse.ArgumentParser(prog="alien-review --check")
    p.add_argument("last_say", help="the last say's record, with the review's other records beside it")
    p.add_argument("--author", action="append", default=[], help="who wrote the change; repeats")
    a = p.parse_args(argv)
    try:
        flags = check(a.last_say, *lineup.lineup(a.author))
    except (lineup.NoLineup, OSError, ValueError) as e:
        print(f"alien-review --check: {records.clean(str(e))}", file=sys.stderr)
        return 2
    for f in flags:
        print(f"FLAG {f}")
    if not flags:
        print("records well-formed")
    return 1 if flags else 0
