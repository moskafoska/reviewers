"""An alien review's records on disk: their names, the header of the request beside each, and whether
a record belongs to a review under the author's lineup."""
import os
import re

from . import lineup

# A record's name, a retry's included: <STEP>-<reviewer>-<pass>[-retry-<n>].md
RECORD = re.compile(r"^([A-Z]+-[0-9])-(astra|gemini|fable)-(find|rule|last)(-retry-[0-9]+)?\.md$")
# What a rule pass leaves beside its ruling: the merged list, and the map back to the finders.
MERGED = re.compile(r"^[A-Z]+-[0-9]-(astra|gemini|fable)-rule(-retry-[0-9]+)?-(findings\.md|map\.json)$")
FIELD = re.compile(
    r"^(policy|author|mode|step|pass|reviewer|commit|base|nonce|find|list|rule|given): *(.+?)\s*$")
MANY = ("find", "list", "rule")  # the fields that hold every value given, not the last


def record_pass(name):
    """The pass a record's name says wrote it (find, rule or last), of any step; else None."""
    m = RECORD.fullmatch(name)
    return m.group(3) if m else None


def record_kind(name, step):
    """A record's reviewer and pass, as "astra-find", if the name is a record of this step; else None."""
    m = RECORD.fullmatch(name)
    return f"{m.group(2)}-{m.group(3)}" if m and m.group(1) == step else None


def names_a_finder(name):
    """Whether a file of this name would tell who found what: a finder's record, a merged list or its map."""
    return record_pass(name) == "find" or bool(MERGED.fullmatch(name))


def beside(record, suffix):
    """The file a record has beside it: beside("x/BUILD-5-astra-find.md", "request.md")."""
    return re.sub(r"\.md$", "", record) + "-" + suffix


def read(path):
    """A record's text; a record that is a link is refused, as the sandbox could plant one."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with open(fd, encoding="utf-8", errors="replace") as f:
        return f.read()


def request_fields(record):
    """The header of the request beside a record."""
    fields = {name: [] for name in MANY}
    inside = False
    for line in read(beside(record, "request.md")).splitlines():
        if line.strip() == "<!-- alien-review":
            inside = True
        elif inside and line.strip() == "-->":
            break
        elif inside and (m := FIELD.match(line.strip())):
            if m.group(1) in MANY:
                fields[m.group(1)].append(m.group(2))
            else:
                fields[m.group(1)] = m.group(2)
    return fields


def policy_flag(fields, author):
    """Why a request's header is not of a review under this policy and author; None where it is."""
    if "policy" not in fields:
        return "it names no policy, so it is from before the author decided the lineup: history only"
    if fields["policy"] != lineup.POLICY:
        return f"its policy is {fields['policy']}, not {lineup.POLICY}"
    if fields.get("author") != author:
        return f"its author is {fields.get('author')}, not {author}"
    return None


def origin_flag(path, author):
    """Why a record does not belong to this author's review, by the request beside it; else None."""
    name = os.path.basename(path)
    try:
        fields = request_fields(path)
    except OSError:
        return f"{name}: its request is missing, so its author is unknown"
    said = policy_flag(fields, author)
    if said is None:
        named = f"{fields.get('step')}-{fields.get('reviewer')}-{fields.get('pass')}"
        said = None if re.sub(r"(-retry-[0-9]+)?\.md$", "", name) == named else f"its request is {named}'s"
    return f"{name}: {said}" if said else None
