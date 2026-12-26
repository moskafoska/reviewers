"""One question to one maker's model: a fresh session in an empty folder, with the user's settings off
where the tool allows it. A call that fails raises; its answer is never guessed or filled in."""
import json
import os
import signal
import subprocess
import tempfile

MODELS = {"astra": "gpt-6-astra", "gemini": "gemini-4-neon", "fable": "claude-fable-5-2"}
TOOLS = {"astra": "codex", "gemini": "agy", "fable": "claude"}


class Failed(Exception):
    """The call gave no usable answer."""


def command(name, prompt, out, timeout, effort="medium"):
    """The tool's argv, and what goes to its stdin."""
    if name == "astra":
        return [TOOLS[name], "exec", "--ephemeral", "--ignore-user-config", "--skip-git-repo-check", "-s", "read-only",
                "-m", MODELS[name], "-c", f"model_reasoning_effort={effort}", "-c", "project_doc_max_bytes=0",
                "-o", out, "-"], prompt
    if name == "gemini":
        return [TOOLS[name], "--model", f"{MODELS[name]}-{effort}", "--disable-slash-commands", "--sandbox",
                "--print-timeout", f"{timeout}s", "-p", prompt], ""
    return [TOOLS[name], "-p", "--model", MODELS[name], "--effort", effort, "--setting-sources", "",
            "--strict-mcp-config", "--no-session-persistence", "--disable-slash-commands", "--tools", ""], prompt


def ask(name, prompt, timeout=240):
    """The model's answer, as text."""
    with tempfile.TemporaryDirectory() as home:
        work, out = os.path.join(home, "work"), os.path.join(home, "answer.txt")
        os.mkdir(work)
        argv, given = command(name, prompt, out, timeout)
        try:
            p = subprocess.Popen(argv, cwd=work, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, start_new_session=True)
        except OSError as e:
            raise Failed(f"{argv[0]} did not start: {e.strerror}") from None
        try:
            said, err = p.communicate(given, timeout=timeout + 10)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            p.communicate()
            raise Failed(f"no answer in {timeout} seconds") from None
        if p.returncode:
            raise Failed(f"{argv[0]} exited {p.returncode}: {(err or said).strip()[-300:]}")
        if os.path.exists(out):
            with open(out, encoding="utf-8") as f:
                said = f.read()
        return said


def parse(text):
    """The one JSON object in an answer."""
    start, end = text.find("{"), text.rfind("}")
    try:
        return json.loads(text[start:end + 1])
    except ValueError:
        raise Failed(f"not JSON: {text.strip()[:200]!r}") from None
