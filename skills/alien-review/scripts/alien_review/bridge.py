"""Inside the sandbox: a loopback port to the proxy's Unix socket, the sandbox's only way out.

bridge.py <port> <socket> [<cert> <key>]

A tool that speaks HTTP over TCP connects to 127.0.0.1:<port>; each connection is copied both ways
to the socket the runner bound in. With a certificate, it first ends TLS, for a tool that accepts
only an https:// origin (Codex): the certificate is signed by a CA the runner makes for this pass
alone, and whose key it deletes once it has signed. A tool that reaches its hosts through
`HTTPS_PROXY` (`agy`) sends `CONNECT` first: the bridge answers it, then ends TLS the same way; the
proxy outside reads the host from each request's `Host` header and forwards only its allowlist.
"""
import socket
import ssl
import sys
import threading
import time


def pump(src, dst):
    try:
        while data := src.recv(65536):
            dst.sendall(data)
    except OSError:
        pass
    finally:
        try:
            dst.shutdown(socket.SHUT_WR)
        except OSError:
            pass


def connect_first(conn):
    """Answers a CONNECT, if the tool sends one; otherwise reads nothing, so TLS starts clean."""
    conn.settimeout(30)
    seen = b""
    while len(seen) < 8 and b"CONNECT "[:len(seen)] == seen:
        seen = conn.recv(8, socket.MSG_PEEK)
        if not seen:
            return
        if len(seen) < 8:
            time.sleep(0.01)
    if seen != b"CONNECT ":
        conn.settimeout(None)
        return
    head = b""
    while not head.endswith(b"\r\n\r\n"):
        byte = conn.recv(1)
        if not byte or len(head) > 8192:
            raise OSError("a CONNECT with no end")
        head += byte
    conn.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
    conn.settimeout(None)


def serve(conn, path, tls):
    try:
        if tls:
            connect_first(conn)
            conn = tls.wrap_socket(conn, server_side=True)
        out = socket.socket(socket.AF_UNIX)
        out.connect(path)
    except (OSError, ssl.SSLError) as e:
        sys.stderr.write(f"bridge: {e}\n")
        conn.close()
        return
    back = threading.Thread(target=pump, args=(out, conn), daemon=True)
    back.start()
    pump(conn, out)
    back.join()
    conn.close()
    out.close()


def main(argv):
    port, path = int(argv[0]), argv[1]
    tls = None
    if len(argv) == 4:
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(argv[2], argv[3])
        tls.set_alpn_protocols(["http/1.1"])
    listener = socket.socket()
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", port))
    listener.listen(16)
    while True:
        conn, _ = listener.accept()
        threading.Thread(target=serve, args=(conn, path, tls), daemon=True).start()


if __name__ == "__main__":
    main(sys.argv[1:])
