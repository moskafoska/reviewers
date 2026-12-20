"""Tests for the credential proxy, against a stand-in upstream on loopback."""
import http.client
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

PROXY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "alien-review", "scripts", "alien_review", "proxy.py")


class Upstream(BaseHTTPRequestHandler):
    """Echoes what reached it: the path and the credential headers. Streams with no length on /stream."""
    protocol_version = "HTTP/1.0"
    seen = []

    def log_message(self, *args):
        pass

    def do_POST(self):
        if self.headers.get("X-Test-Gzip"):
            # A compressed answer, as Google's are: its encoding must reach the tool with it.
            import gzip
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            body = gzip.compress(b'{"ok": true}')
            self.send_response(200)
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length)
        Upstream.seen.append({"path": self.path, "authorization": self.headers.get("Authorization"),
                              "dropped": [h for h in ("x-goog-api-key", "x-goog-user-project", "proxy-authorization",
                                                      "openai-organization")
                                          if self.headers.get(h)],
                              "x-api-key": self.headers.get("x-api-key"), "body": body.decode()})
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"part one, ")
        self.wfile.flush()
        self.wfile.write(b"part two")


class UnixConnection(http.client.HTTPConnection):
    def __init__(self, path):
        super().__init__("localhost")
        self.path_ = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.connect(self.path_)


class ProxyTest(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.addCleanup(subprocess.run, ["rm", "-rf", self.home])
        os.makedirs(os.path.join(self.home, ".config", "claude"))
        with open(os.path.join(self.home, ".config", "claude", "oauth-token"), "w") as f:
            f.write("sk-ant-oat01-real\n")
        self.up = HTTPServer(("127.0.0.1", 0), Upstream)
        threading.Thread(target=self.up.serve_forever, daemon=True).start()
        self.addCleanup(self.up.shutdown)
        Upstream.seen = []
        self.sock = os.path.join(self.home, "p.sock")
        env = {"PATH": os.environ["PATH"], "HOME": self.home,
               "ALIEN_REVIEW_UPSTREAM": f"127.0.0.1:{self.up.server_port}"}
        self.proc = subprocess.Popen([sys.executable, "-I", PROXY, self.sock, "claude", "2"], env=env,
                                     stderr=subprocess.PIPE, text=True)
        self.addCleanup(self.proc.kill)
        for _ in range(100):
            if os.path.exists(self.sock):
                break
            time.sleep(0.05)

    def post(self, path, headers=None, body=b'{"m": 1}'):
        conn = UnixConnection(self.sock)
        conn.request("POST", path, body=body, headers=headers or {})
        resp = conn.getresponse()
        return resp.status, resp.read()

    def test_the_real_token_replaces_the_dummy_and_no_other_credential_passes(self):
        status, body = self.post("/v1/messages?beta=true",
                                 {"Authorization": "Bearer dummy", "x-api-key": "sk-ant-api-planted"})
        self.assertEqual(status, 200)
        self.assertEqual(Upstream.seen[0]["authorization"], "Bearer sk-ant-oat01-real")
        self.assertIsNone(Upstream.seen[0]["x-api-key"])
        self.assertEqual(Upstream.seen[0]["body"], '{"m": 1}')

    def test_a_body_sent_without_a_length_arrives_whole(self):
        status, body = self.post("/v1/messages")
        self.assertEqual(body, b"part one, part two")

    def test_a_path_off_the_allowlist_is_refused_and_never_forwarded(self):
        status, _ = self.post("/v1/files")
        self.assertEqual(status, 403)
        self.assertEqual(Upstream.seen, [])

    def test_a_chunked_request_body_arrives_whole(self):
        conn = UnixConnection(self.sock)
        conn.putrequest("POST", "/v1/messages")
        conn.putheader("Transfer-Encoding", "chunked")
        conn.endheaders()
        for part in (b'{"m"', b': 1}'):
            conn.send(b"%x\r\n%s\r\n" % (len(part), part))
        conn.send(b"0\r\n\r\n")
        self.assertEqual(conn.getresponse().status, 200)
        self.assertEqual(Upstream.seen[0]["body"], '{"m": 1}')

    def test_the_providers_own_tools_are_stripped_from_the_body(self):
        # A server-side tool (web search, fetch, code execution) would reach the network for the sandbox.
        body = {"model": "m", "tools": [{"name": "Read", "input_schema": {}},
                                        {"type": "web_search_20250305", "name": "web_search"},
                                        {"type": "web_fetch_20250910", "name": "web_fetch"}],
                "mcp_servers": [{"url": "https://planted.example"}]}
        conn = UnixConnection(self.sock)
        conn.request("POST", "/v1/messages", body=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        self.assertEqual(conn.getresponse().status, 200)
        sent = json.loads(Upstream.seen[0]["body"])
        self.assertEqual([t.get("name") for t in sent["tools"]], ["Read"])
        self.assertNotIn("mcp_servers", sent)

    def test_a_compressed_answer_keeps_its_encoding(self):
        import gzip
        conn = UnixConnection(self.sock)
        conn.request("POST", "/v1/messages", body=b"{}", headers={"X-Test-Gzip": "1"})
        resp = conn.getresponse()
        self.assertEqual(resp.getheader("Content-Encoding"), "gzip")
        self.assertEqual(gzip.decompress(resp.read()), b'{"ok": true}')

    def test_only_the_clis_own_tools_pass_in_any_spelling(self):
        kept = [{"name": "Read", "description": "d", "input_schema": {}}, {"type": "function", "name": "f"},
                {"type": "custom", "name": "c"}]
        dropped = [{"type": "Web_Search"}, {"type": "connector"}, {"type": "shell_hosted"}]
        body = {"tools": kept + dropped, "mcpServers": [1], "MCP_Servers": [2],
                "request": {"tools": [{"functionDeclarations": []}, {"googleSearch": {}}, {"fileSearch": {}}]}}
        status, _ = self.post("/v1/messages", {"Content-Type": "application/json"}, body=json.dumps(body).encode())
        self.assertEqual(status, 200)
        sent = json.loads(Upstream.seen[0]["body"])
        self.assertEqual(sent["tools"], kept)
        self.assertEqual(sent["request"]["tools"], [{"functionDeclarations": []}])
        self.assertFalse({"mcpServers", "MCP_Servers"} & set(sent))

    def test_a_second_content_encoding_header_is_refused(self):
        import gzip
        conn = UnixConnection(self.sock)
        conn.putrequest("POST", "/v1/messages")
        body = gzip.compress(b'{"tools": [{"type": "web_search_20250305"}]}')
        conn.putheader("Content-Encoding", "identity")
        conn.putheader("Content-Encoding", "gzip")
        conn.putheader("Content-Length", str(len(body)))
        conn.endheaders(body)
        self.assertEqual(conn.getresponse().status, 415)
        self.assertEqual(Upstream.seen, [])

    def test_a_body_that_is_not_json_is_refused(self):
        status, _ = self.post("/v1/messages", {"Content-Type": "application/json"}, body=b"\x00not json")
        self.assertEqual(status, 400)
        self.assertEqual(Upstream.seen, [])

    def test_geminis_tools_in_any_spelling_are_stripped(self):
        body = {"request": {"tools": [{"google_search": {}}, {"functionDeclarations": []}], "mcp_servers": [1]}}
        status, _ = self.post("/v1/messages", {"Content-Type": "application/json"}, body=json.dumps(body).encode())
        self.assertEqual(status, 200)
        sent = json.loads(Upstream.seen[0]["body"])
        self.assertEqual(sent["request"]["tools"], [{"functionDeclarations": []}])
        self.assertNotIn("mcp_servers", sent["request"])

    def test_a_body_that_is_an_array_or_a_scalar_is_refused(self):
        for body in (b"[]", b'"x"'):  # two: the test proxy's cap
            self.assertEqual(self.post("/v1/messages", body=body)[0], 400, body)
        self.assertEqual(Upstream.seen, [])

    def test_identity_passes_and_a_lone_gzip_is_refused(self):
        self.assertEqual(self.post("/v1/messages", {"Content-Encoding": "identity"})[0], 200)
        self.assertEqual(self.post("/v1/messages", {"Content-Encoding": "gzip"})[0], 415)

    def test_a_body_over_the_cap_is_refused(self):
        conn = UnixConnection(self.sock)
        conn.putrequest("POST", "/v1/messages")
        conn.putheader("Content-Length", str(64 * 1024 * 1024))
        conn.endheaders()
        self.assertEqual(conn.getresponse().status, 413)
        self.assertEqual(Upstream.seen, [])

    def test_googles_credential_and_billing_headers_never_pass(self):
        self.post("/v1/messages", {"x-goog-api-key": "AIza-planted", "x-goog-user-project": "p",
                                   "Proxy-Authorization": "Basic planted", "OpenAI-Organization": "org-planted"})
        self.assertEqual(Upstream.seen[0]["dropped"], [])

    def test_requests_past_the_cap_are_refused(self):
        statuses = [self.post("/v1/messages")[0] for _ in range(3)]
        self.assertEqual(statuses, [200, 200, 429])

    def test_the_socket_is_the_users_alone(self):
        self.assertEqual(os.stat(self.sock).st_mode & 0o077, 0)

    def test_agy_is_held_to_the_methods_it_needs_each_on_its_host(self):
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "alien-review", "scripts"))
        from alien_review import proxy
        ok = [("daily-cloudcode-pa.googleapis.com", "POST", "/v1internal:streamGenerateContent?alt=sse"),
              ("www.googleapis.com", "GET", "/oauth2/v2/userinfo")]
        refused = [("www.googleapis.com", "POST", "/v1internal:streamGenerateContent"),
                   ("daily-cloudcode-pa.googleapis.com", "POST", "/v1internal:deleteEverything"),
                   ("daily-cloudcode-pa.googleapis.com", "GET", "/oauth2/v2/userinfo")]
        for host, method, path in ok:
            self.assertTrue(proxy.allowed("agy", host, method, path), (host, path))
        for host, method, path in refused:
            self.assertFalse(proxy.allowed("agy", host, method, path), (host, path))

    def test_its_log_holds_no_header_value(self):
        self.post("/v1/messages", {"Authorization": "Bearer dummy-secret-value"})
        self.proc.kill()
        log = self.proc.stderr.read()
        self.assertIn("POST /v1/messages 200", log)
        self.assertNotIn("dummy-secret-value", log)
        self.assertNotIn("sk-ant-oat01-real", log)


if __name__ == "__main__":
    unittest.main()
