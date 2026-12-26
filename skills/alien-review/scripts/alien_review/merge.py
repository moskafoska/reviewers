"""`alien-review --merge <find> <find> --author <maker>`: one list of both finders' findings.

The referee and the last say share a maker with a finder, so neither is told who found what: the
findings are shuffled and renumbered N1, N2, ..., and a map, kept from both, leads each back to its
record. The runner builds the list itself; the command is for a review run by hand. A finding is
copied whole, with only its finder's ids rewritten, and a record that cannot all be read is refused,
so no finding is lost.
"""
import argparse
import json
import os
import random
import re
import sys

from . import lineup, records

FENCE = re.compile(r"^\s*(`{3,}(?=[^`]*$)|~{3,})")
FINDING = re.compile(r"^### ([A-Z][0-9]+)\. ")
HEADING = re.compile(r"^ {0,3}(#{1,6})\s")
# What starts as a finding does, in whatever form: a heading of any level, or a bold bullet.
DECLARES = re.compile(r"^ {0,3}#{1,6}\W*[A-Za-z][0-9]+(?![A-Za-z0-9])")
BULLET = re.compile(r"^\s*(?:[-*+]|[0-9]+[.)])\s+\*\*([A-Z][0-9]+)(?![A-Za-z0-9])")
LISTED = re.compile(r"^### (N[0-9]+)\. ", re.M)
# The sections of a finder's record, and the whole of what one with no finding says under ## Findings.
SECTION = re.compile(r"^## (?:Findings|Not checked:?)\s*$", re.I)
NONE = re.compile(r"(?:[-*+] )?[*_`]*(?:none|no findings)\.?[*_`]*\.?", re.I)
LETTERS = "".join(r.letter + r.letter.lower() for r in lineup.REVIEWERS.values())
SOME_ID = re.compile(rf"(?<![A-Za-z0-9])[{LETTERS}][0-9]+(?![A-Za-z0-9])")
TITLE = "# Alien review: the findings of both finders, merged\n"


class Unreadable(Exception):
    """A finder's record whose findings cannot all be read."""


def unfenced(lines):
    """Each line, and whether it is outside every code fence; an unclosed fence is refused."""
    out, fence = [], None
    for line in lines:
        m = FENCE.match(line)
        if fence:
            out.append((line, False))
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence) and line.strip() == m.group(1):
                fence = None
        else:
            fence = m.group(1) if m else None
            out.append((line, not m))
    if fence:
        raise Unreadable("a code fence is never closed, which would hide what follows")
    return out


def findings(name, text):
    """A finder's record as {id: its lines}, in the record's order. What starts as a finding does, but
    not in its one form, is refused: read as anything else, the finding would be lost."""
    letter = lineup.REVIEWERS[records.RECORD.fullmatch(name).group(2)].letter
    found, block, seen, inside, stray, bullets = {}, None, False, False, [], []
    for line, plain in unfenced(text.splitlines()):
        heading = HEADING.match(line) if plain else None
        level = len(heading.group(1)) if heading else 0
        declares = plain and DECLARES.match(line)
        if plain and (m := BULLET.match(line)) and m.group(1)[0] == letter:
            bullets.append(m.group(1))
        title = line.startswith("# Alien review: ") and not seen  # which may name any id: the work's own
        named = declares or level and SOME_ID.search(line) and not title
        if level in (1, 2) and not named or plain and line.startswith("REVIEW COMPLETE "):
            if level and (inside or block) and not SECTION.match(line):
                raise Unreadable(f"a heading that would cut the findings short: {line.strip()}")
            block, inside = None, line.strip() == "## Findings"
            seen = seen or inside
        elif named or level == 3 and inside:
            m = FINDING.match(line)
            if not m or m.group(1)[0] != letter:
                raise Unreadable(f"not a finding's heading, `### {letter}<n>. <title>`: {line.strip()}")
            if m.group(1) in found:
                raise Unreadable(f"{m.group(1)} is there twice")
            block = found[m.group(1)] = [line]
        elif block is not None:
            block.append(line)
        elif inside:
            stray.append(line)
    if not seen:
        raise Unreadable("it has no ## Findings")
    if m := SOME_ID.search("\n".join(stray)):
        raise Unreadable(f"it names {m.group(0)} above any finding's heading")
    said = [line.strip() for line in stray if line.strip()]
    if found and said:
        raise Unreadable(f"text above the first finding's heading, which no judge would see: {said[0]}")
    if not found and not (len(said) == 1 and NONE.fullmatch(said[0])):
        raise Unreadable(f"it has no finding's heading, and says not only `None.` but: {' '.join(said)[:200] or 'nothing'}")
    if lost := [ident for ident in bullets if ident not in found]:
        raise Unreadable(f"{lost[0]} is a bullet, not a finding's heading, `### {letter}<n>. <title>`")
    return found


def read_all(texts):
    """The findings of every record, by record and id."""
    found = {}
    for name, text in texts.items():
        try:
            found.update({(name, ident): lines for ident, lines in findings(name, text).items()})
        except Unreadable as e:
            raise Unreadable(records.clean(f"{name}: {e}")) from None
    return found


def rewrite(lines, new):
    """A finding's text with its record's ids replaced. An id in a path or a code fence is evidence, and stays."""
    ident = rf"(?:{'|'.join(sorted(new, key=len, reverse=True))})"
    mention = re.compile(rf"(?<![A-Za-z0-9_/.]){ident}(?:/{ident})*(?![A-Za-z0-9_/]|\.[A-Za-z0-9])")
    def renamed(m):
        return "/".join(new[i] for i in m.group(0).split("/"))
    return "\n".join(mention.sub(renamed, line) if plain else line for line, plain in unfenced(lines)).rstrip()


def render(found, order):
    """The merged list, with the findings numbered in this order."""
    new = {}
    for n, (name, ident) in enumerate(order, 1):
        new.setdefault(name, {})[ident] = f"N{n}"
    blocks = [rewrite(found[key], new[key[0]]) for key in order]
    return "\n\n".join([TITLE + "\n## Findings", *(blocks or ["None."])]) + "\n"


def build(texts):
    """The merged list of these records, {name: text}, and its map."""
    found = read_all(texts)
    order = list(found)
    random.SystemRandom().shuffle(order)
    ids = {f"N{n}": {"record": name, "id": ident} for n, (name, ident) in enumerate(order, 1)}
    return render(found, order), {"records": sorted(texts), "ids": ids}


def listed(text):
    """The ids of a merged list's findings, read as the finders' records are: never from a fence."""
    return [m.group(1) for line, plain in unfenced(text.splitlines()) if plain and (m := LISTED.match(line))]


def differs(texts, text, mapping):
    """Why a list is not what these records and its map give; None where it is."""
    found = read_all(texts)
    try:
        ids = mapping["ids"]
        order = [(ids[f"N{n}"]["record"], ids[f"N{n}"]["id"]) for n in range(1, len(ids) + 1)]
    except (KeyError, TypeError):
        return "its map is not one a merge writes"
    if sorted(order) != sorted(found):
        return "its map does not hold every finding of both records exactly once"
    return None if render(found, order) == text else "it is not the finders' findings, unchanged but for their ids"


def paths(ruling):
    """Where a ruling's merged list and map go."""
    return records.beside(ruling, "findings.md"), records.beside(ruling, "map.json")


def main(argv):
    p = argparse.ArgumentParser(prog="alien-review --merge")
    p.add_argument("find", nargs=2, help="the finders' records, each with its request beside it")
    p.add_argument("--author", action="append", default=[], help="who wrote the change; repeats")
    p.add_argument("--retry", type=int, default=0, help="the retry of the rule pass this list is for")
    a = p.parse_args(argv)
    if a.retry < 0:
        p.error("--retry is a retry's number, 1 or more")
    try:
        author, row = lineup.lineup(a.author)
        names = [os.path.basename(path) for path in a.find]
        first = records.RECORD.fullmatch(names[0])
        step = first.group(1) if first else None
        if sorted(str(records.record_kind(n, step)) for n in names) != row.needs("rule"):
            raise Unreadable(f"the finders are {' and '.join(row.finders)} when {author} wrote the change")
        work = records.work(a.find[0])
        for path in a.find:
            if said := records.origin_flag(path, author, *work):
                raise Unreadable(said)
        text, mapping = build({n: records.read(path) for n, path in zip(names, a.find)})
        ruling = f"{step}-{row.referee}-rule" + (f"-retry-{a.retry}" if a.retry else "") + ".md"
        out = paths(os.path.join(os.path.dirname(a.find[0]), ruling))
        for path, content in zip(out, (text, json.dumps(mapping, indent=1) + "\n")):
            with open(path, "x", encoding="utf-8") as f:
                f.write(content)
    except (lineup.NoLineup, Unreadable, OSError) as e:
        print(f"alien-review --merge: {e}", file=sys.stderr)
        return 2
    print("\n".join(out))
    return 0
