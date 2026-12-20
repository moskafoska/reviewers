"""The export a pass reads: every tracked file of a revision, read from git's objects.

`git ls-tree` and `git cat-file` read the blobs as committed, so the tree's `.gitattributes` can
neither hide a file (`export-ignore`) nor rewrite one (a filter). Symlinks stay links, never
followed; a submodule is left out, as it holds no file of this tree.
"""
import os
import re
import subprocess


def safe_join(root, path):
    full = os.path.normpath(os.path.join(root, path))
    if full != root and not full.startswith(root.rstrip("/") + "/"):
        raise ValueError(f"a path outside the export: {path!r}")
    return full


def git(repo, *args, input_=None):
    env = {"PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin", "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_CONFIG_GLOBAL": "/dev/null", "HOME": "/nonexistent"}
    return subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True, env=env, input=input_).stdout


def blobs(repo, ids):
    """Every blob's content, by id, from one `git cat-file --batch`."""
    out = git(repo, "cat-file", "--batch", input_="".join(f"{i}\n" for i in ids).encode())
    contents, at = {}, 0
    for i in ids:
        header_end = out.index(b"\n", at)
        obj, kind, size = out[at:header_end].decode().split(" ")
        start = header_end + 1
        contents[obj] = out[start:start + int(size)]
        at = start + int(size) + 1
    return contents


def export(repo, sha, out):
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError(f"not a full sha: {sha!r}")
    out = os.path.abspath(out)
    listing = git(repo, "ls-tree", "-r", "-z", "--full-tree", sha).split(b"\0")
    entries = []
    for entry in filter(None, listing):
        meta, path = entry.split(b"\t", 1)
        mode, kind, obj = meta.decode().split(" ")
        path = path.decode("utf-8", "surrogateescape")
        if kind == "commit":
            continue
        if ".git" in path.split("/"):
            raise ValueError(f"a path inside a .git folder: {path!r}")
        entries.append((mode, obj, safe_join(out, path)))
    contents = blobs(repo, sorted({obj for _, obj, _ in entries}))
    for mode, obj, target in entries:
        os.makedirs(os.path.dirname(target), exist_ok=True)
        if mode == "120000":
            os.symlink(contents[obj].decode("utf-8", "surrogateescape"), target)
            continue
        with open(target, "wb") as f:
            f.write(contents[obj])
        os.chmod(target, 0o755 if mode == "100755" else 0o644)
