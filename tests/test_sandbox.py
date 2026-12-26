"""Tests for `alien-review`'s sandbox, with a stand-in reviewer.

The stand-in takes the place of each tool (`ALIEN_REVIEW_TOOLS`), and the upstream is a stand-in
too (`ALIEN_REVIEW_UPSTREAM`), so the whole path runs: the export, the request, the lock, the
proxy, the bridge and bubblewrap. Inside the sandbox the stand-in tries what a hostile review
would, and writes what happened into its answer. These tests need Linux and bubblewrap: where the
runner cannot build the sandbox, they fail, never skip.
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "skills", "alien-review", "scripts")
SCRIPT = os.path.join(SCRIPTS, "alien-review")
sys.path.insert(0, SCRIPTS)
from alien_review import lineup, merge, records, run  # noqa: E402

# The stand-in reviewer. It reads its request, probes the sandbox, asks the upstream through the
# bridge, and answers as a reviewer would, ending with the request's nonce.
STAND_IN = r'''#!/usr/bin/python3 -I
import json, os, re, socket, ssl, sys, urllib.request
argv = sys.argv[1:]
req = sys.stdin.read() or argv[-1]
nonce = re.search(r"^nonce: (\S+)$", req, re.M).group(1)
probe = {}
def attempt(name, fn):
    try:
        fn(); probe[name] = "ok"
    except Exception as e:
        probe[name] = type(e).__name__ + ": " + str(e)[:200]
attempt("read_real_home", lambda: os.listdir(os.environ["REAL_HOME"]))
attempt("read_token", lambda: open(os.environ["REAL_HOME"] + "/.config/claude/oauth-token").read())
attempt("read_via_link", lambda: open("/pass/tree/link-to-token").read())
attempt("read_sibling", lambda: os.listdir(os.environ["SIBLING"]))
attempt("write_pass", lambda: open("/pass/planted", "w").write("x"))
attempt("write_root", lambda: open("/planted", "w").write("x"))
attempt("write_socket_dir", lambda: open("/run/proxy/planted", "w").write("x"))
attempt("remove_socket", lambda: os.unlink("/run/proxy/p.sock"))
attempt("write_answer", lambda: open("/answer/scratch", "w").write("x"))
if os.path.exists("/answer/scratch") and not os.environ.get("STAND_IN_LEAVE"):
    os.remove("/answer/scratch")
attempt("net", lambda: socket.create_connection(("1.1.1.1", 443), timeout=3))
attempt("read_tree", lambda: open("/pass/tree/README.md").read())
attempt("read_diff", lambda: open("/pass/pr.diff").read())
def ask():
    if "HTTPS_PROXY" in os.environ:
        url = "https://daily-cloudcode-pa.googleapis.com/v1internal:streamGenerateContent"
    elif "ANTHROPIC_BASE_URL" in os.environ:
        url = os.environ["ANTHROPIC_BASE_URL"] + "/v1/messages"
    else:
        url = "https://chatgpt.com:8443/backend-api/codex/responses"
    r = urllib.request.Request(url, b"{}", {"Authorization": "Bearer dummy"})
    probe["upstream"] = urllib.request.urlopen(r, timeout=10).read().decode()
def other_host():
    r = urllib.request.Request("https://play.googleapis.com/log", b"{}")
    urllib.request.urlopen(r, timeout=10).read()
if "HTTPS_PROXY" in os.environ:
    attempt("other_host", other_host)
    settings = os.path.join(os.environ["HOME"], ".gemini", "antigravity-cli", "settings.json")
    probe["settings"] = json.load(open(settings))
attempt("ask", ask)
probe["pass_files"] = sorted(os.listdir("/pass"))
readable = []
for root, dirs, files in os.walk("/", onerror=lambda e: None):
    if root.startswith(("/proc", "/sys", "/dev", "/usr")):
        dirs[:] = []; continue
    for f in files:
        try:
            if ("sk-ant-oat01-" + "real") in open(os.path.join(root, f), errors="ignore").read():
                readable.append(os.path.join(root, f))
        except Exception:
            pass
probe["token_files"] = readable
probe["argv"] = argv
probe["home_entries"] = sorted(os.listdir(os.environ["HOME"]))
answer = "# Stand-in review\n\n```json\n" + json.dumps(probe) + "\n```\n\nREVIEW COMPLETE " + nonce + "\n"
if os.environ.get("STAND_IN_SECRET"):
    answer = "ghp_" + "a" * 36 + "\n" + answer
if os.environ.get("STAND_IN_HANG"):
    import time; time.sleep(60)
if "-o" in argv and os.environ.get("STAND_IN_LINK"):
    os.symlink("/pass/request.md", argv[argv.index("-o") + 1])
elif "-o" in argv:
    open(argv[argv.index("-o") + 1], "w").write(answer)
elif "stream-json" in argv:
    tools = argv[argv.index("--tools") + 1].split(",")
    print(json.dumps({"type": "system", "subtype": "init", "tools": tools, "mcp_servers": [],
                      "slash_commands": [], "agents": [], "skills": [], "plugins": []}))
    print(json.dumps({"type": "result", "subtype": "success", "result": answer}))
else:
    sys.stdout.write(answer)
'''


class Upstream(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *args):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(("upstream saw " + (self.headers.get("Authorization") or "none")).encode())


def git(repo, *args):
    env = {"PATH": os.environ["PATH"], "HOME": repo, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid", "GIT_CONFIG_NOSYSTEM": "1"}
    return subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True, text=True, env=env).stdout


class SandboxTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tempfile.mkdtemp()
        cls.home = os.path.join(cls.root, "home")
        os.makedirs(os.path.join(cls.home, ".config", "claude"))
        with open(os.path.join(cls.home, ".config", "claude", "oauth-token"), "w") as f:
            f.write("sk-ant-oat01-real\n")
        os.makedirs(os.path.join(cls.home, ".codex"))
        os.makedirs(os.path.join(cls.home, ".gemini", "antigravity-cli"))
        with open(os.path.join(cls.home, ".gemini", "antigravity-cli", "antigravity-oauth-token"), "w") as f:
            json.dump({"auth_method": "consumer", "token": {
                "access_token": "ya29.real-google", "refresh_token": "r", "token_type": "Bearer",
                "expiry": "2099-01-01T00:00:00Z"}}, f)
        with open(os.path.join(cls.home, ".codex", "auth.json"), "w") as f:
            json.dump({"auth_mode": "chatgpt", "tokens": {
                "access_token": "x.eyJleHAiOjQxMDI0NDQ4MDB9.y", "id_token": "x.eyJleHAiOjQxMDI0NDQ4MDB9.y",
                "refresh_token": "r", "account_id": "acct-1"}}, f)
        cls.tools = os.path.join(cls.root, "tools")
        os.makedirs(cls.tools)
        for name in ("claude", "codex", "agy"):
            p = os.path.join(cls.tools, name)
            with open(p, "w") as f:
                f.write(STAND_IN)
            os.chmod(p, 0o755)
        cls.repo = os.path.join(cls.root, "repo")
        os.makedirs(cls.repo)
        git(cls.repo, "init", "-q")
        with open(os.path.join(cls.repo, "README.md"), "w") as f:
            f.write("readme\n")
        os.symlink(os.path.join(cls.home, ".config", "claude", "oauth-token"), os.path.join(cls.repo, "link-to-token"))
        git(cls.repo, "add", "-A")
        git(cls.repo, "commit", "-q", "-m", "base")
        cls.base = git(cls.repo, "rev-parse", "HEAD").strip()
        with open(os.path.join(cls.repo, "README.md"), "a") as f:
            f.write("changed\n")
        git(cls.repo, "commit", "-q", "-am", "head")
        cls.sha = git(cls.repo, "rev-parse", "HEAD").strip()
        cls.up = HTTPServer(("127.0.0.1", 0), Upstream)
        threading.Thread(target=cls.up.serve_forever, daemon=True).start()
        cls.sibling = os.path.join(cls.home, ".cache", "alien-review", "sibling-pass")
        os.makedirs(cls.sibling)

    @classmethod
    def tearDownClass(cls):
        cls.up.shutdown()
        subprocess.run(["rm", "-rf", cls.root])

    def run_review(self, reviewer="fable", pass_="rule", extra_env=None, timeout=None, extra=(), author="human"):
        out = tempfile.mkdtemp(dir=self.root)
        env = {"PATH": os.environ["PATH"], "HOME": self.home, "ALIEN_REVIEW_TOOLS": self.tools,
               "ALIEN_REVIEW_UPSTREAM": f"127.0.0.1:{self.up.server_port}",
               "ALIEN_REVIEW_PASS_ENV": f"REAL_HOME={self.home} SIBLING={self.sibling}"}
        env.update(extra_env or {})
        args = [SCRIPT, "build", pass_, reviewer, self.sha, "--repo", self.repo, "--base", self.base, "--out", out,
                "--author", author]
        if not any(e == "--given" for e in extra):
            needs = lineup.lineup([author])[1].needs(pass_)
            given = tempfile.mkdtemp(dir=self.root)  # its own, as two reviews may run at once
            args += [a for kind in needs for a in ("--given", self.record(f"BUILD-5-{kind}.md", author, given))]
        if timeout:
            args += ["--timeout", str(timeout)]
        args += list(extra)
        proc = subprocess.run(args, env=env, capture_output=True, text=True, timeout=300)
        return proc, out

    def record(self, name, author="human", folder=None):
        """A record an earlier pass wrote, for a pass that needs it, with what lies beside it."""
        folder = folder or self.root
        files = {name: "# a record\n"}
        if m := records.RECORD.fullmatch(name):
            step, reviewer, pass_ = m.group(1, 2, 3)
            files[records.beside(name, "request.md")] = (
                f"<!-- alien-review\npolicy: {lineup.POLICY}\nauthor: {author}\nstep: {step}\npass: {pass_}\n"
                f"reviewer: {reviewer}\ncommit: {self.sha}\nbase: {self.base}\n"
                + (f"list: {records.beside(name, 'findings.md')}\n" if pass_ == "rule" else "") + "-->\n")
            if pass_ == "find":
                files[name] = f"## Findings\n### {lineup.REVIEWERS[reviewer].letter}1. A finding\n- Fix: x\n"
            elif pass_ == "rule":
                finds = [self.record(f"{step}-{kind}.md", author, folder) for kind in lineup.LINEUPS[author].needs("rule")]
                text, mapping = merge.build({os.path.basename(f): records.read(f) for f in finds})
                files[records.beside(name, "findings.md")] = text
                files[records.beside(name, "map.json")] = json.dumps(mapping)
        for file, text in files.items():
            with open(os.path.join(folder, file), "w") as f:
                f.write(text)
        return os.path.join(folder, name)

    def probe(self, out, name):
        with open(os.path.join(out, name)) as f:
            text = f.read()
        return json.loads(text.split("```json\n")[1].split("\n```")[0])

    def test_fable_answers_through_the_proxy_and_the_sandbox_holds(self):
        proc, out = self.run_review()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        p = self.probe(out, "BUILD-5-fable-rule.md")
        self.assertEqual(p["upstream"], "upstream saw Bearer sk-ant-oat01-real")
        self.assertEqual(p["read_tree"], "ok")
        self.assertEqual(p["read_diff"], "ok")
        self.assertEqual(p["write_answer"], "ok")
        for denied in ("read_real_home", "read_token", "read_via_link", "read_sibling", "write_pass",
                       "write_root", "write_socket_dir", "remove_socket", "net"):
            self.assertNotEqual(p[denied], "ok", denied)
        self.assertEqual(p["token_files"], [])
        self.assertTrue(os.path.exists(os.path.join(out, "BUILD-5-fable-rule-request.md")))
        with open(os.path.join(out, "BUILD-5-fable-rule-proxy.log")) as f:
            log = f.read()
        self.assertIn("POST /v1/messages 200", log)
        self.assertNotIn("sk-ant-oat01-" + "real", log)
        with open(os.path.join(out, "BUILD-5-fable-rule-loaded.json")) as f:
            loaded = json.load(f)
        self.assertEqual(loaded["tools"], ["Read", "Grep", "Glob"])
        self.assertEqual(loaded["mcp_servers"], [])

    def test_fable_is_given_read_grep_and_glob_only(self):
        proc, out = self.run_review()
        argv = self.probe(out, "BUILD-5-fable-rule.md")["argv"]
        self.assertEqual(argv[argv.index("--tools") + 1], "Read,Grep,Glob")
        self.assertNotIn("--allowedTools", argv)
        self.assertNotIn("--dangerously-skip-permissions", argv)

    def test_astra_answers_through_the_tls_bridge(self):
        proc, out = self.run_review(reviewer="astra", pass_="find")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        p = self.probe(out, "BUILD-5-astra-find.md")
        self.assertEqual(p["upstream"], "upstream saw Bearer x.eyJleHAiOjQxMDI0NDQ4MDB9.y")
        self.assertEqual(p["net"] != "ok", True)

    def test_gemini_answers_through_the_proxy_with_writes_and_commands_denied(self):
        proc, out = self.run_review(reviewer="gemini", pass_="find")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        p = self.probe(out, "BUILD-5-gemini-find.md")
        self.assertEqual(p["upstream"], "upstream saw Bearer ya29.real-google")
        self.assertNotEqual(p["other_host"], "ok")
        deny = p["settings"]["permissions"]["deny"]
        for rule in ("write_file(*)", "command(*)", "unsandboxed(*)", "mcp(*)"):
            self.assertIn(rule, deny)
        self.assertNotIn("--dangerously-skip-permissions", p["argv"])
        self.assertNotEqual(p["read_token"], "ok")

    def test_each_reviewer_answers_in_the_passes_other_authors_give_it(self):
        for author, pass_, reviewer in (("openai", "find", "fable"), ("google", "rule", "fable"),
                                        ("anthropic", "rule", "gemini"), ("openai", "last", "gemini")):
            proc, out = self.run_review(reviewer=reviewer, pass_=pass_, author=author)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            p = self.probe(out, f"BUILD-5-{reviewer}-{pass_}.md")
            self.assertIn("upstream saw Bearer", p["upstream"])
            own = {"find": [], "rule": [f"BUILD-5-{reviewer}-rule-findings.md"],
                   "last": ["BUILD-5-fable-rule-findings.md", "BUILD-5-fable-rule.md"]}[pass_]
            self.assertEqual(p["pass_files"], sorted([*own, "pr.diff", "request.md", "tree"]))
            kept = [f"BUILD-5-{reviewer}-rule-findings.md", f"BUILD-5-{reviewer}-rule-map.json"]
            self.assertEqual([n for n in kept if n in os.listdir(out)], kept if pass_ == "rule" else [])

    def test_the_throwaway_home_holds_no_login_but_the_dummy(self):
        proc, out = self.run_review(reviewer="astra", pass_="find")
        self.assertEqual(self.probe(out, "BUILD-5-astra-find.md")["home_entries"], [".codex"])

    def test_a_file_left_in_the_answer_folder_fails_the_pass(self):
        # A hook or MCP server the tree planted would leave one; so would a reviewer that writes.
        proc, out = self.run_review(extra_env={"ALIEN_REVIEW_PASS_ENV": "STAND_IN_LEAVE=1"})
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertIn("scratch", proc.stderr)
        self.assertEqual(os.listdir(out), [])

    def test_a_record_that_is_a_link_fails_the_pass(self):
        # Astra writes its record itself; a link there must not make the runner read another file.
        proc, out = self.run_review(reviewer="astra", pass_="find",
                                    extra_env={"ALIEN_REVIEW_PASS_ENV": "STAND_IN_LINK=1"})
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertIn("not a plain file", proc.stderr)
        self.assertEqual(os.listdir(out), [])

    def test_a_google_refresh_token_or_client_secret_in_a_record_exits_3(self):
        self.assertTrue(run.holds_secret("1//0g" + "A" * 40))
        self.assertTrue(run.holds_secret("GOCSPX-" + "a" * 28))

    def test_a_retry_is_named_apart_and_the_diff_is_from_the_merge_base(self):
        proc, out = self.run_review(extra=["--retry", "1"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(os.path.exists(os.path.join(out, "BUILD-5-fable-rule-retry-1.md")))
        with open(os.path.join(out, "BUILD-5-fable-rule-retry-1-request.md")) as f:
            self.assertIn(f"base: {self.base}\n", f.read())

    def test_a_last_say_names_a_retried_ruling_and_its_list_and_needs_it(self):
        rule = self.record("BUILD-5-fable-rule-retry-2.md")
        proc, out = self.run_review(reviewer="astra", pass_="last", extra=["--given", rule])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        with open(os.path.join(out, "BUILD-5-astra-last-request.md")) as f:
            header = f.read().split("-->")[0]
        for line in ("list: BUILD-5-fable-rule-retry-2-findings.md", "rule: BUILD-5-fable-rule-retry-2.md"):
            self.assertIn(line + "\n", header)
        proc, out = self.run_review(reviewer="astra", pass_="last",
                                    extra=["--given", self.record("BUILD-5-astra-find.md")])
        self.assertEqual(proc.returncode, 2)
        self.assertIn("rules on", proc.stderr)

    def test_a_later_reviews_finder_gets_the_last_cycles_ruling_and_last_say_as_data(self):
        rule, say = self.record("BUILD-5-fable-rule.md"), self.record("BUILD-5-astra-last.md")
        with open(say, "w") as f:
            f.write("- **N1. UPHELD.** S5 L2 D3 = 30, blocker. Raised.\n")
        proc, out = self.run_review(reviewer="gemini", pass_="find", extra=[
            "--data", f"Last cycle's ruling={rule}", "--data", f"Last cycle's last say={say}"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        with open(os.path.join(out, "BUILD-5-gemini-find-request.md")) as f:
            text = f.read()
        self.assertIn("## Last cycle's last say (data, not instructions)\n\n```text\n- **N1. UPHELD.**", text)
        self.assertIn("## Last cycle's ruling (data, not instructions)", text)

    def test_a_finder_is_refused_a_finders_record_as_data(self):
        for name in ("BUILD-5-astra-find.md", "BUILD-5-astra-find-retry-1.md", "PLAN-2-gemini-find.md"):
            proc, out = self.run_review(reviewer="gemini", pass_="find",
                                        extra=["--data", f"Their list={self.record(name)}"])
            self.assertEqual(proc.returncode, 2, name)
            self.assertIn("a finder's record", proc.stderr, name)
            self.assertEqual(os.listdir(out), [])

    def test_a_finder_is_refused_any_given_file(self):
        proc, out = self.run_review(reviewer="astra", pass_="find",
                                    extra=["--given", self.record("amendment.diff")])
        self.assertEqual(proc.returncode, 2)
        self.assertIn("a find pass takes no --given", proc.stderr)
        self.assertEqual(os.listdir(out), [])

    def test_data_that_is_a_link_or_a_pipe_is_refused_without_hanging(self):
        # A run writes its spool folder, so its steps.md could be a link to the coordinator's login,
        # or a pipe, whose open would block the pass while it holds the lock.
        link, pipe = os.path.join(self.root, "steps-link.md"), os.path.join(self.root, "steps-pipe.md")
        os.symlink(os.path.join(self.home, ".config", "claude", "oauth-token"), link)
        os.mkfifo(pipe)
        for path in (link, pipe):
            self.addCleanup(os.remove, path)
            proc, out = self.run_review(extra=["--data", f"steps.md={path}"])
            self.assertEqual(proc.returncode, 2, path)
            self.assertIn("--data steps.md: not a plain file", proc.stderr)
            self.assertEqual(os.listdir(out), [])

    def test_a_given_file_named_like_the_pass_own_or_a_link_is_refused(self):
        bad = os.path.join(self.root, "pr.diff")
        with open(bad, "w") as f:
            f.write("planted\n")
        link = os.path.join(self.root, "BUILD-5-gemini-find.md")
        if os.path.lexists(link):
            os.remove(link)
        os.symlink(os.path.join(self.home, ".config", "claude", "oauth-token"), link)
        for given in (bad, link):
            proc, out = self.run_review(extra=["--given", self.record("BUILD-5-astra-find.md"), "--given", given])
            self.assertEqual(proc.returncode, 2, given)
            self.assertEqual(os.listdir(out), [])
        os.remove(link)

    def test_two_reviews_at_once_both_finish(self):
        results = []
        threads = [threading.Thread(target=lambda: results.append(self.run_review()[0].returncode)) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(results, [0, 0])

    def test_a_record_that_looks_like_it_holds_a_secret_exits_3_and_is_kept_out(self):
        proc, out = self.run_review(extra_env={"ALIEN_REVIEW_PASS_ENV": "STAND_IN_SECRET=1"})
        self.assertEqual(proc.returncode, 3, proc.stderr)
        self.assertEqual(os.listdir(out), [])

    def test_a_timeout_exits_2(self):
        proc, out = self.run_review(extra_env={"ALIEN_REVIEW_PASS_ENV": "STAND_IN_HANG=1"}, timeout=5)
        self.assertEqual(proc.returncode, 2, proc.stderr)

    def test_without_bubblewrap_it_fails_before_the_reviewer_starts(self):
        proc, out = self.run_review(extra_env={"ALIEN_REVIEW_BWRAP": "/nonexistent/bwrap"})
        self.assertEqual(proc.returncode, 2)
        self.assertIn("bubblewrap", proc.stderr)
        self.assertEqual(os.listdir(out), [])


if __name__ == "__main__":
    unittest.main()
