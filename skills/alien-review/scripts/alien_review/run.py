"""One pass of an alien review, in a sandbox: `alien-review <mode> <pass> <reviewer> <sha>`.

mode is plan (PLAN-2) or build (BUILD-5); pass is find, rule or last. --author says who wrote the
change, and lineup.py then says which reviewer has each pass; any other is refused. The pass gets a
folder of its own: the export of <sha>, the diff from --base, what --given names (the finders'
records as one list that says nothing of who found what), and its request, written from fixed
fields. The reviewer runs in bubblewrap with no network, a throwaway home and a dummy token; the
credential proxy outside adds the real login. Its record, its request and the proxy's log go to
--out as <STEP>-<reviewer>-<pass>.md, ...-request.md and ...-proxy.log. A rule pass also leaves the
merged list it ruled on and its map.

Exit codes: 0 done; 2 a failure or a timeout, nothing written to --out; 3 the record looks like it
holds a secret, so it is kept out of --out (and so of the records), in the pass's folder.
"""
import argparse
import base64
import fcntl
import json
import os
import re
import secrets
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
from functools import lru_cache

from . import check, export, lineup, merge, proxy, records, request

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(os.path.dirname(HERE))  # the skill's folder, which holds briefs/
STEP = {"plan": "PLAN-2", "build": "BUILD-5"}
BINARY = {"astra": "codex", "fable": "claude", "gemini": "agy"}
PORT = 8443  # the bridge's port, on the sandbox's own loopback
CAP = 400  # the requests one pass may send through the proxy
MAX_RECORD = 2 * 1024 * 1024

SECRETS = [
    r"sk-ant-[A-Za-z0-9_-]{20,}", r"\bsk-[A-Za-z0-9_-]{32,}", r"\bgh[pousr]_[A-Za-z0-9]{30,}",
    r"github_pat_[A-Za-z0-9_]{30,}", r"\bAKIA[0-9A-Z]{16}\b", r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    r"\bxox[abprs]-[A-Za-z0-9-]{10,}", r"\bAIza[0-9A-Za-z_-]{35}\b", r"\bya29\.[0-9A-Za-z_-]{20,}",
    r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}",
    r"\b1//0[0-9A-Za-z_-]{30,}", r"GOCSPX-[A-Za-z0-9_-]{20,}",
]
AGY_MAX_REQUEST = 120 * 1024  # agy takes the request as one argument, which Linux caps at 128 KiB


class Failure(Exception):
    pass


def fail(msg):
    raise Failure(msg)


def parse(argv):
    p = argparse.ArgumentParser(prog="alien-review")
    p.add_argument("mode", choices=sorted(STEP))
    p.add_argument("pass_", metavar="pass", choices=["find", "rule", "last"])
    p.add_argument("reviewer", choices=sorted(BINARY))
    p.add_argument("sha")
    p.add_argument("--author", action="append", default=[],
                   help=f"who wrote the change, base to head: {', '.join(lineup.AUTHORS)}; repeats")
    p.add_argument("--repo", default=os.getcwd(), help="the repository under review; the current folder by default")
    p.add_argument("--base", required=True, help="the commit the diff is taken from: the PR's base")
    p.add_argument("--out", required=True, help="where the record and its request go")
    p.add_argument("--given", action="append", default=[], help="an earlier pass's record, or the amendment's diff")
    p.add_argument("--data", action="append", default=[], help="TITLE=FILE: text the request holds fenced, as data")
    p.add_argument("--timeout", type=int, default=1800)
    p.add_argument("--effort", choices=["medium", "high"], default="medium",
                   help="medium for built reviews; high where the owner asks it")
    p.add_argument("--retry", type=int, default=0, help="a retry's number, so its record is named apart")
    a = p.parse_args(argv)
    try:
        a.author, a.row = lineup.lineup(a.author)
    except lineup.NoLineup as e:
        p.error(str(e))
    if (a.pass_, a.reviewer) not in a.row.passes():
        who = " and ".join(r for pass_, r in a.row.passes() if pass_ == a.pass_)
        p.error(f"{a.pass_} is not {a.reviewer}'s pass when {a.author} wrote the change: it is {who}'s")
    if a.retry < 0:
        p.error("--retry is a retry's number, 1 or more")
    if not re.fullmatch(r"[0-9a-f]{40}", a.sha) or not re.fullmatch(r"[0-9a-f]{40}", a.base):
        p.error("the commits are full shas")
    a.data = [tuple(item.partition("=")[::2]) for item in a.data]  # (title, path)
    refuse_inputs(a, p)
    return a


def refuse_inputs(a, p):
    """Finders are blind to one another, and the judges to who found what: no pass gets a file that
    tells it as data, and a finder gets no earlier pass's file. Refused here, before the lock, which
    can wait behind another review."""
    if a.pass_ == "find" and a.given:
        p.error("a find pass takes no --given: a later review's finders get the last cycle's rulings as --data")
    for title, path in a.data:
        if records.names_a_finder(os.path.basename(path)):
            p.error(f"--data {title}: a finder's record, a merged list or its map; no pass is told who found what")


def stand_in():
    """The tests' stand-in tools, upstream and extra sandbox variables, honoured only together."""
    tools = os.environ.get("ALIEN_REVIEW_TOOLS")
    return tools if tools and os.environ.get("ALIEN_REVIEW_UPSTREAM") else None


def tool_path(reviewer):
    name = BINARY[reviewer]
    base = stand_in() or os.path.expanduser("~/.local/bin")
    path = os.path.realpath(os.path.join(base, name))
    if not os.access(path, os.X_OK):
        fail(f"{name} is not installed at {path}")
    return path


@lru_cache(maxsize=1)
def bwrap():
    path = os.environ.get("ALIEN_REVIEW_BWRAP") or shutil.which("bwrap")
    if not path or not os.access(path, os.X_OK):
        fail("bubblewrap (bwrap) is missing: the sandbox cannot be built, so the review does not run")
    probe = subprocess.run([path, "--unshare-all", "--ro-bind", "/", "/", "--", "/bin/true"], capture_output=True)
    if probe.returncode != 0:
        fail(f"bubblewrap cannot build a sandbox here: {probe.stderr.decode(errors='replace').strip()}")
    return path


def lock(tool):
    """One review at a time per login: a second waits for the first."""
    root = os.path.expanduser("~/.cache/alien-review")
    os.makedirs(root, mode=0o700, exist_ok=True)
    fd = os.open(os.path.join(root, f"{tool}.lock"), os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(fd, fcntl.LOCK_EX)
    return fd


def brief(pass_):
    path = os.path.join(SKILL, "briefs", f"{pass_}.md")
    with open(path) as f:
        return f.read()


def prepare(a, work):
    folder = os.path.join(work, "pass")
    os.makedirs(os.path.join(folder, "tree"))
    export.export(a.repo, a.sha, os.path.join(folder, "tree"))
    # From the merge base, as GitHub shows a PR: a PR behind its base shows only its own change.
    # --text: the tree's .gitattributes cannot turn a hunk into a binary patch.
    diff = export.git(a.repo, "diff", "--no-ext-diff", "--no-textconv", "--text", f"{a.base}...{a.sha}")
    with open(os.path.join(folder, "pr.diff"), "wb") as f:
        f.write(diff)
    lists, rules, others = records_given(a, work, folder)
    data = {title: read_plain(path, f"--data {title}").decode(errors="replace") for title, path in a.data}
    nonce = secrets.token_hex(8)
    text = request.write(mode=a.mode, step=STEP[a.mode], pass_=a.pass_, reviewer=a.reviewer, author=a.author,
                         sha=a.sha, base=a.base, nonce=nonce, lists=lists, rule=rules, given=others, brief=brief(a.pass_), data=data)
    if a.reviewer == "gemini" and len(text.encode()) > AGY_MAX_REQUEST:
        fail("the request is too long for agy's one argument: shorten the --data text")
    with open(os.path.join(folder, "request.md"), "w") as f:
        f.write(text)
    return folder, nonce, text


def read_plain(path, what):
    """A given file's bytes; the pass fails where it is not a plain file."""
    try:
        return records.read_bytes(path)
    except OSError as e:
        fail(f"{what}: not a plain file ({e.strerror})")


RESERVED = {"pr.diff", "request.md", "tree"}  # the pass's own files, which a given file may not replace


def records_given(a, work, folder):
    """Puts what --given names in the pass's folder, a plain file each under a name of its own. The
    finders' records go in as one merged list, never themselves; a ruling brings the list it ruled
    on. Any other file, such as the amendment's diff, the header names as given:."""
    texts, others, kinds = {}, [], []
    for path in a.given:
        name = os.path.basename(path)
        if name in RESERVED or not re.fullmatch(r"[A-Za-z0-9._-]+", name) or name in [*texts, *others]:
            fail(f"--given {name}: a name the pass already holds, or not a plain file name")
        if records.record_pass(name) or records.names_a_finder(name):
            kinds.append(records.record_kind(name, STEP[a.mode]) or name)
            texts[name] = read_plain(path, f"--given {name}").decode(errors="replace")
        else:
            others.append(name)
            put(folder, name, read_plain(path, f"--given {name}"))
    need = a.row.needs(a.pass_)
    if sorted(kinds) != need:
        fail(f"a {a.pass_} pass rules on {', '.join(need) or 'no record'}, once each; "
             f"given the records {', '.join(kinds) or 'none'} and the other files {', '.join(others) or 'none'}")
    commit = None if a.mode == "plan" and a.pass_ == "last" else a.sha  # the last say reads the amended plan
    for path in a.given:
        if os.path.basename(path) in texts and (said := records.origin_flag(path, a.author, commit, a.base)):
            fail(f"--given {said}")
    if a.pass_ == "rule":
        return [merged(a, work, folder, texts)], [], others
    for name, text in texts.items():  # the last say's one ruling, and the list beside it
        path = next(p for p in a.given if os.path.basename(p) == name)
        lists = merge.paths(path)[0]
        put(folder, name, text.encode())
        put(folder, os.path.basename(lists), read_plain(lists, "the ruling's merged list"))
        flags = []
        check.merged_ids(path, STEP[a.mode], a.author, a.row, flags)  # else only --check would tell, too late
        if flags:
            fail(f"--given {name}: {'; '.join(map(records.clean, flags))}")
    return [os.path.basename(merge.paths(name)[0]) for name in texts], list(texts), others


def put(folder, name, data):
    with open(os.path.join(folder, name), "wb") as f:
        f.write(data)


def merged(a, work, folder, texts):
    """The finders' records as one list, in the pass's folder; its map stays outside, in work."""
    try:
        text, mapping = merge.build(texts)
    except merge.Unreadable as e:
        fail(f"--given {e}: it goes back to its finder, as a retry")
    list_name, map_name = merge.paths(record_name(a))
    put(folder, list_name, text.encode())
    put(work, map_name, (json.dumps(mapping, indent=1) + "\n").encode())
    return list_name


def record_name(a):
    return f"{STEP[a.mode]}-{a.reviewer}-{a.pass_}" + (f"-retry-{a.retry}" if a.retry else "") + ".md"


def tls(work, names):
    """A CA for this pass alone, its key deleted once it has signed the leaf for the tool's hosts."""
    t = os.path.join(work, "tls")
    os.makedirs(t)
    def openssl(*args):
        subprocess.run(["openssl", *args], check=True, capture_output=True, cwd=t)
    openssl("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj", "/CN=alien-review pass",
         "-addext", "basicConstraints=critical,CA:TRUE", "-addext", "keyUsage=critical,keyCertSign,cRLSign",
         "-addext", "subjectKeyIdentifier=hash", "-keyout", "ca.key", "-out", "ca.pem")
    openssl("req", "-newkey", "rsa:2048", "-nodes", "-subj", f"/CN={names[0]}", "-keyout", "leaf.key", "-out", "leaf.csr")
    with open(os.path.join(t, "ext"), "w") as f:
        f.write("subjectAltName=" + ",".join(f"DNS:{n}" for n in names) + "\nbasicConstraints=critical,CA:FALSE\n"
                "keyUsage=critical,digitalSignature,keyEncipherment\nextendedKeyUsage=serverAuth\n"
                "subjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid,issuer\n")
    openssl("x509", "-req", "-in", "leaf.csr", "-CA", "ca.pem", "-CAkey", "ca.key", "-CAcreateserial", "-days", "1",
         "-extfile", "ext", "-out", "leaf.pem")
    os.remove(os.path.join(t, "ca.key"))
    with open(os.path.join(t, "bundle.crt"), "wb") as out:
        for src in ("/etc/ssl/certs/ca-certificates.crt", os.path.join(t, "ca.pem")):
            with open(src, "rb") as f:
                out.write(f.read())
    with open(os.path.join(t, "hosts"), "w") as f:
        f.write("127.0.0.1 localhost chatgpt.com\n")
    return t


def dummy_codex_home(work):
    """A ChatGPT login with no secret in it: unsigned tokens, and the real account id, which routes."""
    with open(os.path.expanduser("~/.codex/auth.json")) as f:
        account = json.load(f)["tokens"]["account_id"]
    def encode(part):
        return base64.urlsafe_b64encode(json.dumps(part).encode()).rstrip(b"=").decode()
    claims = {"exp": int(time.time()) + 86400, "iat": int(time.time()), "email": "reviewer@example.invalid",
              "https://api.openai.com/auth": {"chatgpt_plan_type": "pro", "chatgpt_account_id": account}}
    token = f"{encode({'alg': 'none'})}.{encode(claims)}.dW5zaWduZWQ"
    path = os.path.join(work, "auth.json")
    with open(path, "w") as f:
        json.dump({"OPENAI_API_KEY": None, "auth_mode": "chatgpt",
                   "last_refresh": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                   "tokens": {"id_token": token, "access_token": token, "refresh_token": "none", "account_id": account}}, f)
    return path


AGY_DENY = ["write_file(*)", "command(*)", "unsandboxed(*)", "read_url(*)", "execute_url(*)", "download_url(*)",
            "mcp(*)"]


def agy_settings(work):
    """agy's settings for the pass: every tool but reading files is denied."""
    path = os.path.join(work, "agy-settings.json")
    with open(path, "w") as f:
        json.dump({"permissions": {"deny": AGY_DENY, "allow": ["read_file(*)"]}}, f)
    return path


def dummy_agy_login(work):
    """agy's login with no secret in it: dummy tokens that do not expire during the pass."""
    path = os.path.join(work, "agy-login.json")
    expiry = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 86400))
    with open(path, "w") as f:
        json.dump({"auth_method": "consumer", "id_token_email": "reviewer@example.invalid",
                   "token": {"access_token": "none", "refresh_token": "none", "token_type": "Bearer",
                             "expires_in": 86400, "expiry": expiry}}, f)
    return path


def tls_binds(work, names):
    """The pass's CA in the sandbox's bundle, and the bridge's leaf for the tool's hosts."""
    t = tls(work, names)
    binds = ["--ro-bind", os.path.join(t, "bundle.crt"), "/etc/ssl/certs/ca-certificates.crt",
             "--ro-bind", os.path.join(t, "leaf.pem"), "/opt/tls/leaf.pem",
             "--ro-bind", os.path.join(t, "leaf.key"), "/opt/tls/leaf.key"]
    env = {"SSL_CERT_FILE": "/etc/ssl/certs/ca-certificates.crt"}
    return binds, env, ["/opt/tls/leaf.pem", "/opt/tls/leaf.key"]


def fable_command(a, work):
    env = {"ANTHROPIC_BASE_URL": f"http://127.0.0.1:{PORT}", "CLAUDE_CODE_OAUTH_TOKEN": "sk-ant-oat01-none",
           "DISABLE_AUTOUPDATER": "1", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"}
    argv = ["/opt/tool", "-p", "--model", lineup.REVIEWERS["fable"].model, "--effort", a.effort, "--tools", "Read,Grep,Glob",
            "--strict-mcp-config", "--setting-sources", "", "--no-session-persistence",
            # Its first event is its own record of what it loaded: tools, MCP servers, skills.
            "--output-format", "stream-json", "--verbose"]
    return [], env, [], argv


def astra_command(a, work):
    binds, env, leaf = tls_binds(work, ["chatgpt.com"])
    binds += ["--ro-bind", os.path.join(work, "tls", "hosts"), "/etc/hosts",
              "--ro-bind", dummy_codex_home(work), "/home/reviewer/.codex/auth.json"]
    # Codex runs its shell tool through a helper it looks for beside itself.
    helper = os.path.join(os.path.dirname(tool_path(a.reviewer)), "codex-code-mode-host")
    if not stand_in():
        if not os.access(helper, os.X_OK):
            fail(f"codex-code-mode-host is not installed at {helper}")
        binds += ["--ro-bind", helper, "/opt/codex-code-mode-host"]
    env["CODEX_HOME"] = "/home/reviewer/.codex"
    # Codex's own sandbox cannot nest inside bubblewrap's, so it is off: bubblewrap is the sandbox.
    argv = ["/opt/tool", "exec", "--ephemeral", "--ignore-user-config", "--skip-git-repo-check",
            "-s", "danger-full-access", "-m", lineup.REVIEWERS["astra"].model, "-c", f"model_reasoning_effort={a.effort}",
            "-c", f"chatgpt_base_url=https://chatgpt.com:{PORT}/backend-api/", "-C", "/pass",
            # Plain bodies, which the proxy reads to strip the provider's own tools (it refuses others).
            "-c", "features.enable_request_compression=false",
            "-o", "/answer/record.md", "-"]
    return binds, env, leaf, argv


def gemini_command(a, work):
    # agy reaches Google's hosts through HTTPS_PROXY: the bridge answers CONNECT and ends TLS.
    binds, env, leaf = tls_binds(work, list(proxy.AGY_ALLOW))
    binds += ["--ro-bind", dummy_agy_login(work), "/home/reviewer/.gemini/antigravity-cli/antigravity-oauth-token",
              "--ro-bind", agy_settings(work), "/home/reviewer/.gemini/antigravity-cli/settings.json"]
    bridge_url = f"http://127.0.0.1:{PORT}"
    env.update({"HTTPS_PROXY": bridge_url, "https_proxy": bridge_url, "AGY_CLI_DISABLE_AUTO_UPDATE": "true",
                "TERM": "dumb"})
    # No flag that skips or pre-approves a permission. The settings' deny list refuses a write
    # or a command in agy's own permission control, before it runs.
    argv = ["/opt/tool", "--model", f"{lineup.REVIEWERS['gemini'].model}-{a.effort}", "--disable-slash-commands",
            "--print-timeout", f"{max(60, a.timeout - 60)}s", "-p"]
    return binds, env, leaf, argv


COMMANDS = {"fable": fable_command, "astra": astra_command, "gemini": gemini_command}


def command(a, work):
    """The sandbox's mounts, its environment, the bridge's arguments and the tool's own argv."""
    binds, env, leaf, argv = COMMANDS[a.reviewer](a, work)
    env = {"HOME": "/home/reviewer", "PATH": "/usr/bin:/bin", "TMPDIR": "/tmp", "LANG": "C.UTF-8", **env}
    if stand_in():
        for pair in os.environ.get("ALIEN_REVIEW_PASS_ENV", "").split():
            k, _, v = pair.partition("=")
            env[k] = v
    binds = ["--ro-bind", tool_path(a.reviewer), "/opt/tool"] + binds
    return binds, env, ["/opt/bridge.py", str(PORT), "/run/proxy/p.sock", *leaf], argv


def bwrap_args(a, work, folder, answer, sock):
    binds, env, bridge, argv = command(a, work)
    args = [bwrap(), "--unshare-all", "--die-with-parent", "--new-session", "--clearenv",
            "--ro-bind", "/usr", "/usr", "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
            "--symlink", "usr/bin", "/bin", "--symlink", "usr/sbin", "/sbin",
            "--ro-bind", "/etc/ssl", "/etc/ssl", "--ro-bind-try", "/etc/ca-certificates", "/etc/ca-certificates",
            "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", "--tmpfs", "/home", "--dir", "/home/reviewer",
            "--ro-bind", folder, "/pass", "--bind", answer, "/answer",
            # Read-only: connecting to the proxy's socket needs no write, and the folder is the host's.
            "--ro-bind", sock, "/run/proxy",
            "--ro-bind", os.path.join(HERE, "bridge.py"), "/opt/bridge.py"] + binds + ["--remount-ro", "/"]
    for k, v in env.items():
        args += ["--setenv", k, v]
    # The bridge first, then the tool once the bridge's port answers (exit 97 if it never does).
    # agy takes the request as its -p argument; the others read it on stdin.
    script = (f"python3 -I {' '.join(shlex.quote(b) for b in bridge)} & i=0; "
              f"until python3 -I -c 'import socket; socket.create_connection((\"127.0.0.1\", {PORT}), 1)' "
              "2>/dev/null; do i=$((i+1)); [ $i -lt 100 ] || exit 97; sleep 0.05; done; "
              + ('exec "$@" "$(cat /pass/request.md)" < /dev/null' if a.reviewer == "gemini"
                 else 'exec "$@" < /pass/request.md'))
    return args + ["--chdir", "/pass", "--", "/bin/sh", "-c", script, "sh", *argv]


def run_tool(a, work, args, sock, timeout):
    """Runs the sandbox beside its proxy, for at most timeout seconds; returns its stdout."""
    proxy_env = {"PATH": "/usr/bin:/bin", "HOME": os.path.expanduser("~")}
    if stand_in():
        proxy_env["ALIEN_REVIEW_UPSTREAM"] = os.environ["ALIEN_REVIEW_UPSTREAM"]
    with open(os.path.join(work, "proxy.log"), "w") as log:
        proxied = subprocess.Popen([sys.executable, "-I", os.path.join(HERE, "proxy.py"),
                                    os.path.join(sock, "p.sock"), BINARY[a.reviewer], str(CAP)],
                                   env=proxy_env, stderr=log, start_new_session=True)
        try:
            sandboxed = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
            try:
                out, err = sandboxed.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                os.killpg(sandboxed.pid, signal.SIGKILL)
                sandboxed.communicate()
                fail(f"the review timed out after {timeout}s")
        finally:
            os.killpg(proxied.pid, signal.SIGTERM)
    with open(os.path.join(work, "tool.log"), "wb") as f:
        f.write(err)
    if sandboxed.returncode != 0:
        fail(f"the reviewer exited {sandboxed.returncode}: {err.decode(errors='replace')[-800:]}")
    return out


def sandbox(a, work, folder, timeout):
    answer = os.path.join(work, "answer")
    sock = os.path.join(work, "sock")
    os.makedirs(answer)
    os.makedirs(sock, mode=0o700)
    out = run_tool(a, work, bwrap_args(a, work, folder, answer, sock), sock, timeout)
    # Only the reviewer's record may be there (Astra writes its own, the others' stdout is it): a
    # planted hook or MCP server, or a reviewer that writes, would leave something else.
    extra = sorted(set(os.listdir(answer)) - ({"record.md"} if a.reviewer == "astra" else set()))
    if extra:
        fail(f"the answer folder holds more than the record: {', '.join(extra)}")
    if a.reviewer == "astra":
        return read_record(os.path.join(answer, "record.md"))
    if a.reviewer == "fable":
        text, loaded = stream_json(out)
        with open(os.path.join(work, "loaded.json"), "w") as f:
            json.dump(loaded, f, indent=1)
        return text
    return out.decode(errors="replace")


def read_record(path):
    """The record the sandbox wrote: a plain file, never a link to another, and of a record's size."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError:
        fail("the reviewer's record is missing, or not a plain file")
    with os.fdopen(fd, "rb") as f:
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
            fail("the reviewer's record is not a plain file")
        data = f.read(MAX_RECORD + 1)
    if len(data) > MAX_RECORD:
        fail("the reviewer's record is larger than a record")
    return data.decode(errors="replace")


def stream_json(out):
    """Claude's stream-json: its init event (what it loaded) and its result (the answer)."""
    init, result = None, None
    for line in out.decode(errors="replace").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("type") == "system" and event.get("subtype") == "init" and init is None:
            init = event
        elif event.get("type") == "result":
            result = event
    if init is None or result is None or not isinstance(result.get("result"), str):
        fail("Claude's output held no init event or no result")
    keep = ("tools", "mcp_servers", "slash_commands", "agents", "skills", "plugins", "model", "cwd")
    return result["result"], {k: init.get(k) for k in keep if k in init}


def holds_secret(text):
    return any(re.search(p, text) for p in SECRETS)


def beside_record(a, work, folder):
    """What goes to --out beside the record and its request, as (file, its name there): the proxy's log,
    what Claude loaded and, for a rule pass, the merged list it ruled on and its map."""
    name = record_name(a)
    list_name, map_name = merge.paths(name)
    files = ((os.path.join(work, "proxy.log"), records.beside(name, "proxy.log")),
             (os.path.join(work, "loaded.json"), records.beside(name, "loaded.json")),
             (os.path.join(folder, list_name), list_name), (os.path.join(work, map_name), map_name))
    return [(source, kept) for source, kept in files if os.path.exists(source)]


def side_files(a, work, folder):
    """The text of each of those, for the scan for secrets."""
    for source, _ in beside_record(a, work, folder):
        with open(source, errors="replace") as f:
            yield f.read()


def keep(a, work, folder, record, text):
    """Writes the pass's files to --out."""
    name = record_name(a)
    os.makedirs(a.out, exist_ok=True)
    for path, content in ((name, record), (records.beside(name, "request.md"), text)):
        with open(os.path.join(a.out, path), "w") as f:
            f.write(content)
    for source, kept in beside_record(a, work, folder):
        shutil.copyfile(source, os.path.join(a.out, kept))


def main(argv):
    a = parse(argv)
    name = record_name(a)[:-len(".md")]
    os.makedirs(os.path.expanduser("~/.cache/alien-review"), mode=0o700, exist_ok=True)
    work = tempfile.mkdtemp(prefix=f"{name}-", dir=os.path.expanduser("~/.cache/alien-review"))
    try:
        bwrap()
        fd = lock(BINARY[a.reviewer])
        try:
            folder, nonce, text = prepare(a, work)
            record = sandbox(a, work, folder, a.timeout)
        finally:
            os.close(fd)
        if not record.rstrip().endswith(f"REVIEW COMPLETE {nonce}"):
            fail("the record does not end with its nonce: an incomplete or foreign answer")
        if any(holds_secret(t) for t in (record, text, *side_files(a, work, folder))):
            # The pass's folder stays, on purpose, for the owner to read; nothing reaches --out.
            print(f"STOP: a record looks like it holds a secret; it is kept out, in {work}", file=sys.stderr)
            return 3
        keep(a, work, folder, record, text)
        shutil.rmtree(work)
        print(os.path.join(a.out, f"{name}.md"))
        return 0
    except (Failure, Exception) as e:
        # The pass's folder stays, its logs with it, so a STOP shows its cause; it holds no secret.
        print(f"alien-review: {type(e).__name__}: {e}; the pass's folder is {work}", file=sys.stderr)
        return 2
