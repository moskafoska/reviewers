"""`alien-review --check <last say>`: checks an alien review's records against the grammar.

The grammar is the one the briefs in `../../briefs/` give. The last say's request, beside it as
`<last say>-request.md` with `.md` dropped first, names the step, the commit and the records: the
finders' lists (`find:`) and the referee's rulings (`rule:`). Fable's rulings stand unless the last
say amends them; the last say's lines replace the ones they amend. It checks the records' form,
not whether the steps happened.
"""
import os
import re
import sys

ALLOWED = {"PLAN-2": {"PLAN-1", "PLAN-3"}, "BUILD-5": {"BUILD-1", "PLAN-1", "SHIP-1"}}
FORWARD = {"PLAN-3", "SHIP-1"}

ID = r"[AG][0-9]+"
FINDING = re.compile(rf"^### ({ID})\. ")
STARTS_RULING = re.compile(r"^- \*\*")
# A note's head is a label and a colon: `- **Checked:**`, `- **Re-checked AC2:**`.
NOTE = re.compile(r"^- \*\*[A-Za-z][^*:]*:\*\*")
# A finding id, in either case, so a slipped `a2.` makes a bullet a ruling, held to the grammar.
NAMES_ID = re.compile(r"(?<![A-Za-z0-9])[AGag][0-9]+(?![A-Za-z0-9])")
UPHELD = re.compile(
    rf"^- \*\*({ID})\. UPHELD\.\*\* S([1-5]) L([1-5]) D([1-5]) = ([0-9]+), (blocker|fixed|caveat)\.(?: |$)"
)
DISMISSED = re.compile(rf"^- \*\*({ID})\. DISMISSED\.\*\*(?: |$)")
DUPLICATE = re.compile(rf"^- \*\*({ID})\. DUPLICATE of ({ID})\.\*\*(?: |$)")
AMENDED_SOLUTION = re.compile(rf"^- \*\*({ID})\.\*\*\s*$")
REQUEST_FIELD = re.compile(r"^(mode|step|pass|reviewer|commit|base|nonce|find|rule|given): *(.+?)\s*$")
# A record's name, a retry's included: <STEP>-<reviewer>-<pass>[-retry-<n>].md
RECORD = re.compile(r"^([A-Z]+-[0-9])-(astra|gemini|fable)-(find|rule|last)(-retry-[0-9]+)?\.md$")
# The records each pass rules on, by reviewer and pass, once each. The runner holds a pass to it too.
NEEDS = {"find": [], "rule": ["astra-find", "gemini-find"], "last": ["astra-find", "gemini-find", "fable-rule"]}


def record_pass(name):
    """The pass a record's name says wrote it (find, rule or last), of any step; else None."""
    m = RECORD.fullmatch(name)
    return m.group(3) if m else None


def record_kind(name, step):
    """A record's reviewer and pass, as "astra-find", if the name is a record of this step; else None."""
    m = RECORD.fullmatch(name)
    return f"{m.group(2)}-{m.group(3)}" if m and m.group(1) == step else None


class Ruling:
    def __init__(self, ident, kind, scores=None, disposition=None, of=None):
        self.ident, self.kind, self.scores, self.disposition, self.of = ident, kind, scores, disposition, of
        self.solution = None  # "solution" or "open"
        self.solution_rejected = False


def read(path):
    """A record's lines; a record that is a link is refused, as the sandbox could plant one."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with open(fd, encoding="utf-8", errors="replace") as f:
        return f.read().splitlines()


def request_fields(last_say):
    path = re.sub(r"\.md$", "", last_say) + "-request.md"
    fields = {"find": [], "rule": []}
    inside = False
    for line in read(path):
        if line.strip() == "<!-- alien-review":
            inside = True
        elif inside and line.strip() == "-->":
            break
        elif inside and (m := REQUEST_FIELD.match(line.strip())):
            if m.group(1) in ("find", "rule"):
                fields[m.group(1)].append(m.group(2))
            else:
                fields[m.group(1)] = m.group(2)
    return fields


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


def check(last_say):
    return inspect(last_say)[0]


def inspect(last_say):
    """The records' flags, and the last say's GOTO and head; both None where it has no verdict."""
    flags = []
    folder = os.path.dirname(os.path.abspath(last_say))
    try:
        fields = request_fields(last_say)
    except OSError as e:
        return [f"the last say's request is missing: {e.filename}"], None, None
    if not request_shape(fields, flags):
        return flags, None, None
    found = finders_ids(folder, fields["find"], flags)
    final = referee_rulings(folder, fields["rule"], flags)
    fable = {k: (v.disposition, v.solution) for k, v in final.items()}
    say = read(last_say)
    verdict_at = next((i for i, line in enumerate(say) if line.strip() == "## Verdict"), None)
    amend(final, say[:verdict_at] if verdict_at is not None else say, flags)
    cross_check(found, final, flags)
    goto, head = verdict(say, verdict_at, flags)
    if goto is not None:
        check_verdict(fields, final, fable, goto, head, flags)
    return [clean(f) for f in flags], goto, head


def clean(text):
    """A flag as it prints: a record's text with no control character, which a terminal would obey."""
    return re.sub(r"[\x00-\x1f\x7f-\x9f]", "?", text)


def request_shape(fields, flags):
    if fields.get("step") not in ALLOWED:
        flags.append(f"the request names no step the alien review has: {fields.get('step')}")
    if fields.get("pass") != "last" or fields.get("reviewer") != "astra":
        flags.append("the request is not the last say's (pass last, reviewer astra)")
    named = [(n, record_kind(n, fields.get("step")), field) for field in ("find", "rule") for n in fields[field]]
    for name, kind, field in named:
        if kind is None or not kind.endswith(field):
            flags.append(f"{field}: {name} is not a record of this step's {field}")
    if sorted(k for _, k, _ in named if k) != sorted(NEEDS["last"]):
        flags.append("the request does not name one Astra list, one Gemini list and one ruling")
    return not flags


def finders_ids(folder, names, flags):
    found = []
    for name in names:
        try:
            found += [m.group(1) for line in read(os.path.join(folder, name)) if (m := FINDING.match(line))]
        except OSError:
            flags.append(f"a finder's record the request names is missing: {name}")
    return found


def referee_rulings(folder, names, flags):
    final = {}
    for name in names:
        try:
            for r in rulings(read(os.path.join(folder, name)), flags, name, skip_notes=True):
                final[r.ident] = r
        except OSError:
            flags.append(f"the referee's record the request names is missing: {name}")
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
                r.solution = final[r.ident].solution  # re-scored: Fable's solution carries forward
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
        if r.kind == "upheld":
            check_scores(r, flags)
            if r.disposition in ("blocker", "fixed") and r.solution is None:
                flags.append(f"{ident}: upheld {r.disposition} with no Solution: or OPEN:")


def check_verdict(fields, final, fable, goto, head, flags):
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
        if goto in FORWARD and standing(step, r, fable.get(ident)):
            flags.append(f"{ident}: GOTO {goto} goes forward over a standing {r.disposition} finding")


def standing(step, r, by_fable):
    """A finally upheld blocker or fixed finding that still stands at this step."""
    if r.kind != "upheld" or r.disposition not in ("blocker", "fixed"):
        return False
    if step == "BUILD-5":
        return True
    # At PLAN-2 the coordinator applied Fable's solutions before the last say read the head.
    applied = by_fable and by_fable[0] in ("blocker", "fixed") and by_fable[1] == "solution"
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
    if len(argv) != 1:
        print("usage: alien-review --check <last say>", file=sys.stderr)
        return 2
    try:
        flags = check(argv[0])
    except (OSError, ValueError) as e:
        print(f"alien-review --check: {clean(str(e))}", file=sys.stderr)
        return 2
    for f in flags:
        print(f"FLAG {f}")
    if not flags:
        print("records well-formed")
    return 1 if flags else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
