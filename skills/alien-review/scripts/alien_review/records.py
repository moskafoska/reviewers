"""An alien review's records on disk: their names, the header of the request beside each, and whether
a record belongs to a review under the author's lineup."""
import errno
import os
import re
import stat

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


def read_bytes(path):
    """A file's bytes, if the file itself is a plain file: not a link, nor a pipe, which would hang
    the reader. A run's spool folder could plant either. The folders above it are not checked: the
    coordinator names them."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with open(fd, "rb") as f:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError(errno.EINVAL, "a pipe, a device or the like", path)
        return f.read()


def read(path):
    """A record's text."""
    return read_bytes(path).decode(errors="replace")


def clean(text):
    """A message as it prints: a record's text with no control character, which a terminal would obey."""
    return re.sub(r"[\x00-\x1f\x7f-\x9f]", "?", text)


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


def work(record):
    """The commit and the base a record's request names; None for one it does not name."""
    try:
        fields = request_fields(record)
    except OSError:
        return None, None
    return fields.get("commit"), fields.get("base")


def origin_flag(path, author, commit, base):
    """Why a record does not belong to this author's review of this commit and base, by the request
    beside it; else None. A commit or base given as None is not compared, but the request names one."""
    name = os.path.basename(path)
    try:
        fields = request_fields(path)
    except OSError:
        return f"{name}: its request is missing, so its author is unknown"
    said = policy_flag(fields, author) or name_flag(name, fields) or work_flag(fields, commit, base) \
        or inputs_flag(name, fields)
    return clean(f"{name}: {said}") if said else None


def name_flag(name, fields):
    named = f"{fields.get('step')}-{fields.get('reviewer')}-{fields.get('pass')}"
    return None if re.sub(r"(-retry-[0-9]+)?\.md$", "", name) == named else f"its request is {named}'s"


def work_flag(fields, commit, base):
    """Why a request is not for this commit and base."""
    for field, want in (("commit", commit), ("base", base)):
        if field not in fields:
            return f"it names no {field}"
        if want is not None and fields[field] != want:
            return f"its {field} is {fields[field]}, not {want}"
    return None


def inputs_flag(name, fields):
    """Why a find or a rule pass was not given what it judges: the referee its one merged list, a finder none."""
    if record_pass(name) == "last":
        return None
    for field in ("find", "rule"):
        if fields[field]:
            return f"its request names {field}: {', '.join(fields[field])}, which that pass is not given"
    want = [beside(name, "findings.md")] if record_pass(name) == "rule" else []
    if fields["list"] != want:
        return f"its request names the lists {', '.join(fields['list']) or 'none'}, not {', '.join(want) or 'none'}"
    return None
