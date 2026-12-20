"""The credential proxy: outside the sandbox, it adds the login to each request a reviewer sends.

proxy.py <socket> <tool> <cap>

It listens on a Unix socket that the runner binds into the sandbox, and speaks plain HTTP/1.1 on
it. For each request it checks the method and path against the tool's allowlist, counts it
against the review's cap, drops every credential header the sandbox sent (the sandbox holds a dummy
token), adds the real one, and forwards the request over TLS to the tool's one upstream. A body the
upstream sends without a length is reframed as chunked, so the client sees where it ends. It never
logs a header's value. A WebSocket upgrade is refused: the tools fall back to HTTPS.

The login is read from the user's own files, as the tools keep them: `~/.config/claude/oauth-token`,
`~/.codex/auth.json` and `~/.gemini/antigravity-cli/antigravity-oauth-token`. It refreshes the
ChatGPT and Google tokens itself when they are within five minutes of expiring, with each tool's
own OAuth client, writing the file back atomically. `agy` reaches several Google hosts: the
request's `Host` header picks one, and only the allowlist's are forwarded.
"""
import base64
import calendar
import fcntl
import http.client
import json
import os
import re
import socketserver
import ssl
import sys
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler

# Headers the proxy sets itself, or that hold for one hop only.
HOP = {"connection", "keep-alive", "proxy-connection", "transfer-encoding", "te", "trailer", "upgrade", "host",
       "content-length"}
# Credential and billing headers the sandbox could plant; the proxy adds the real login itself.
CREDENTIALS = {"authorization", "proxy-authorization", "x-api-key", "chatgpt-account-id", "cookie",
               "x-goog-api-key", "x-goog-user-project", "x-goog-iam-authorization-token"}
# A request goes out as plain JSON the proxy has read; an answer keeps its encoding, relayed as sent.
REQUEST_DROP = HOP | CREDENTIALS | {"content-encoding"}
RESPONSE_DROP = HOP | {"set-cookie"}
# And any header whose name suggests a credential, an account or a project to bill.
CREDENTIAL_NAME = re.compile(r"(?i)auth|token|key|secret|cookie|session-|organization|project|proxy")
MAX_BODY = 32 * 1024 * 1024
# The tools a request may carry: the CLIs' own, which run inside the sandbox. Each tool the providers
# run on their side would reach the network for the sandbox, so anything else is dropped, whatever
# its spelling. What the three CLIs send, read from their requests (2026-11-28): Claude, tools
# with no type; Codex, none; Gemini, functionDeclarations.
CLIENT_TYPES = {"function", "custom"}
GEMINI_CLIENT_KEYS = {"functiondeclarations"}
CLAUDE_TOOL_KEYS = {"name", "description", "inputschema", "deferloading", "cachecontrol"}
CODEX_CLIENT = "app_EMoamEEZ73f0CkXaXp7hrann"
CODEX_TOKEN_URL = "https://auth.openai.com/oauth/token"
# agy's installed-app OAuth client. Its secret is not committed here: the proxy reads the
# candidates from the installed binary when it refreshes, and holds none of them after.
AGY_CLIENT_ID = "1071006060591-tmhssin2h21lcre235vtolojh4g403ep.apps.googleusercontent.com"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"

ALLOW = {
    "claude": [("POST", r"/v1/messages(\?beta=true)?")],
    "codex": [("POST", r"/backend-api/codex/responses"), ("GET", r"/backend-api/wham/accounts/check(\?.*)?"),
              ("GET", r"/backend-api/codex/models(\?.*)?")],
}
UPSTREAM = {"claude": "api.anthropic.com", "codex": "chatgpt.com"}
# agy's hosts, each with the methods it was seen to need (2026-11-28).
AGY_METHODS = r"(streamGenerateContent|loadCodeAssist|fetchAvailableModels|fetchUserInfo|fetchAdminControls" \
              r"|listExperiments|retrieveUserQuotaSummary|writeTrajectoryAcls)"
AGY_ALLOW = {
    "daily-cloudcode-pa.googleapis.com": [("POST", rf"/v1internal:{AGY_METHODS}(\?.*)?")],
    "cloudcode-pa.googleapis.com": [("POST", rf"/v1internal:{AGY_METHODS}(\?.*)?")],
    "www.googleapis.com": [("GET", r"/oauth2/v2/userinfo(\?.*)?")],
}


def allowed(tool, host, method, path):
    rules = AGY_ALLOW.get(host, []) if tool == "agy" else ALLOW[tool]
    return any(m == method and re.fullmatch(p, path) for m, p in rules)


def write_back(path, data):
    """Writes a login file atomically and durably, private to the user, never through a planted link."""
    tmp = path + ".alien-review"
    try:
        os.unlink(tmp)
    except FileNotFoundError:
        pass
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(data, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def strip_server_tools(data):
    """Keeps only the CLIs' own tools in a JSON body, and drops any MCP field. A body that is not a
    JSON object raises, so the proxy forwards only what it has read and written again."""
    body = json.loads(data)
    if not isinstance(body, dict):
        raise ValueError("a body that is not a JSON object")
    holders = [body, body.get("request")] if isinstance(body.get("request"), dict) else [body]
    for holder in holders:
        for key in [k for k in holder if normal(k).startswith("mcp")]:
            del holder[key]
        tools = holder.get("tools")
        if isinstance(tools, list):
            holder["tools"] = [t for t in tools if client_tool(t)]
        elif tools is not None:
            del holder["tools"]
    return json.dumps(body).encode()


def normal(key):
    return str(key).replace("_", "").replace("-", "").lower()


def client_tool(tool):
    """A tool the CLI runs itself: typed function or custom, untyped with Claude's fields alone, or
    Gemini's functionDeclarations alone."""
    if not isinstance(tool, dict):
        return False
    if "type" in tool:
        return normal(tool["type"]) in CLIENT_TYPES
    keys = {normal(k) for k in tool}
    return keys <= CLAUDE_TOOL_KEYS or keys <= GEMINI_CLIENT_KEYS


def home(*parts):
    return os.path.join(os.path.expanduser("~"), *parts)


def jwt_exp(token):
    try:
        payload = token.split(".")[1]
        return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))).get("exp", 0)
    except (IndexError, ValueError):
        return 0


REFRESH = threading.Lock()


class login_lock:
    """The refresh lock: across threads, and across proxies of passes run at once (flock)."""

    def __init__(self, path):
        self.path = path + ".alien-review.lock"

    def __enter__(self):
        REFRESH.acquire()
        self.fd = os.open(self.path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        fcntl.flock(self.fd, fcntl.LOCK_EX)

    def __exit__(self, *exc):
        os.close(self.fd)
        REFRESH.release()


def codex_login():
    path = home(".codex", "auth.json")
    with login_lock(path):
        with open(path) as f:
            auth = json.load(f)
        tokens = auth["tokens"]
        if jwt_exp(tokens["access_token"]) < time.time() + 300:
            body = json.dumps({"client_id": CODEX_CLIENT, "grant_type": "refresh_token",
                               "refresh_token": tokens["refresh_token"], "scope": "openid profile email"})
            req = urllib.request.Request(CODEX_TOKEN_URL, body.encode(), {"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=60) as r:
                fresh = json.load(r)
            for key in ("access_token", "id_token", "refresh_token"):
                if fresh.get(key):
                    tokens[key] = fresh[key]
            auth["last_refresh"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            write_back(path, auth)
        return {"Authorization": f"Bearer {tokens['access_token']}", "chatgpt-account-id": tokens["account_id"]}


def agy_login():
    path = home(".gemini", "antigravity-cli", "antigravity-oauth-token")
    with login_lock(path):
        with open(path) as f:
            login = json.load(f)
        token = login["token"]
        expiry = calendar.timegm(time.strptime(token["expiry"][:19], "%Y-%m-%dT%H:%M:%S"))
        if expiry < time.time() + 300:
            fresh = google_refresh(token["refresh_token"])
            token["access_token"] = fresh["access_token"]
            token["expires_in"] = fresh.get("expires_in", 3599)
            token["expiry"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + token["expires_in"]))
            write_back(path, login)
        return {"Authorization": f"Bearer {token['access_token']}"}


def google_refresh(refresh_token):
    with open(os.path.realpath(home(".local", "bin", "agy")), "rb") as f:
        candidates = sorted(set(re.findall(rb"GOCSPX-[A-Za-z0-9_-]{28}", f.read())))
    for secret in (c.decode() for c in candidates):
        body = urllib.parse.urlencode({"client_id": AGY_CLIENT_ID, "client_secret": secret,
                                       "grant_type": "refresh_token", "refresh_token": refresh_token})
        try:
            with urllib.request.urlopen(GOOGLE_TOKEN_URL, body.encode(), timeout=60) as r:
                fresh = json.load(r)
        except urllib.error.HTTPError as e:
            if e.code in (400, 401):
                continue
            raise
        return fresh
    raise RuntimeError("no secret in agy's binary refreshes its login: sign in again")


def credential(tool):
    if tool == "agy":
        return agy_login()
    if tool == "claude":
        with open(home(".config", "claude", "oauth-token")) as f:
            return {"Authorization": f"Bearer {f.read().strip()}"}
    return codex_login()


def upstream(tool, host):
    """The upstream connection; ALIEN_REVIEW_UPSTREAM (host:port, plain HTTP) is the tests' stand-in."""
    stand_in = os.environ.get("ALIEN_REVIEW_UPSTREAM")
    if stand_in:
        h, port = stand_in.rsplit(":", 1)
        return http.client.HTTPConnection(h, int(port), timeout=600)
    return http.client.HTTPSConnection(host, 443, context=ssl.create_default_context(), timeout=600)


def target(tool, host_header):
    """The upstream host: the tool's one, or for agy the Host header's, if it is on the allowlist."""
    if tool != "agy":
        return UPSTREAM[tool]
    host = (host_header or "").split(":")[0].lower()
    return host if host in AGY_ALLOW else None


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "alien-review"

    def log_message(self, *args):
        pass

    def refuse(self, status, why):
        self.server.log(f"{self.command} {self.path.split('?')[0]} refused: {why}")
        self.send_response(status)
        self.send_header("Content-Length", "0")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True

    def body(self):
        if self.headers.get("Transfer-Encoding", "").lower() == "chunked":
            parts, total = [], 0
            while True:
                size = int(self.rfile.readline(64).split(b";")[0], 16)
                total += size
                if size < 0 or total > MAX_BODY:
                    raise ValueError("a body over the cap")
                if size == 0:
                    while self.rfile.readline(8192) not in (b"\r\n", b"\n", b""):
                        pass
                    return b"".join(parts)
                parts.append(self.rfile.read(size))
                self.rfile.readline(64)
        length = int(self.headers.get("Content-Length") or 0)
        if length < 0 or length > MAX_BODY:
            raise ValueError("a body over the cap")
        return self.rfile.read(length) if length else None

    def handle_any(self):
        try:
            self.forward()
        except Exception as e:  # a failed refresh or upstream: the tool gets an answer, the log the cause
            self.server.log(f"{self.command} {self.path.split('?')[0]} failed: {type(e).__name__}: {e}"[:300])
            try:
                self.send_response(502)
                self.send_header("Content-Length", "0")
                self.send_header("Connection", "close")
                self.end_headers()
            except OSError:
                pass
            self.close_connection = True

    def forward(self):
        tool = self.server.tool
        if self.headers.get("Upgrade"):
            return self.refuse(501, "no upgrade")
        host = target(tool, self.headers.get("Host"))
        if host is None:
            return self.refuse(403, f"host {self.headers.get('Host', '')[:80]!r} not on the allowlist")
        if not allowed(tool, host, self.command, self.path):
            return self.refuse(403, "not on the allowlist")
        if not self.server.count():
            return self.refuse(429, "the review's request cap is spent")
        if any(v.strip().lower() != "identity" for v in self.headers.get_all("Content-Encoding") or []):
            return self.refuse(415, "an encoded body, which the proxy cannot read")
        try:
            data = self.body()
        except ValueError as e:
            return self.refuse(413, str(e))
        if data:
            try:
                data = strip_server_tools(data)
            except (ValueError, UnicodeDecodeError):
                return self.refuse(400, "a body that is not a JSON object")
        headers = {k: v for k, v in self.headers.items()
                   if k.lower() not in REQUEST_DROP and not CREDENTIAL_NAME.search(k)}
        headers.update(credential(tool))
        if data is not None:
            headers["Content-Length"] = str(len(data))
        conn = upstream(tool, host)
        conn.request(self.command, self.path, body=data, headers=headers)
        resp = conn.getresponse()
        self.server.log(f"{self.command} {host if tool == 'agy' else ''}{self.path.split('?')[0]} {resp.status}")
        self.relay(resp)

    def relay(self, resp):
        self.send_response(resp.status)
        length = resp.getheader("Content-Length")
        for k, v in resp.getheaders():
            if k.lower() not in RESPONSE_DROP:
                self.send_header(k, v)
        empty = self.command == "HEAD" or resp.status in (204, 304)
        if length is not None:
            self.send_header("Content-Length", length)
        elif not empty:
            self.send_header("Transfer-Encoding", "chunked")
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            while not empty:
                chunk = resp.read1(65536)
                if length is None:
                    self.wfile.write(b"%x\r\n%s\r\n" % (len(chunk), chunk))
                elif chunk:
                    self.wfile.write(chunk)
                self.wfile.flush()
                if not chunk:
                    break
        except (BrokenPipeError, ConnectionResetError):
            pass
        self.close_connection = True

    do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = do_HEAD = handle_any


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True

    def __init__(self, path, tool, cap):
        self.tool, self.left, self.lock = tool, cap, threading.Lock()
        old = os.umask(0o077)
        try:
            super().__init__(path, Handler)
        finally:
            os.umask(old)

    def count(self):
        with self.lock:
            self.left -= 1
            return self.left >= 0

    def log(self, line):
        sys.stderr.write(f"{time.strftime('%H:%M:%S')} {line}\n")
        sys.stderr.flush()


def main(argv):
    path, tool, cap = argv[0], argv[1], int(argv[2])
    if tool not in ALLOW and tool != "agy":
        raise SystemExit(f"no proxy for {tool}")
    Server(path, tool, cap).serve_forever()


if __name__ == "__main__":
    main(sys.argv[1:])
