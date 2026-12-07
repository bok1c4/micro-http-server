"""Integration tests: each test starts one program from bin/ and talks to
it over real sockets on 127.0.0.1. Run with `make test`.

The servers use fixed ports (4242), so tests run one at a time."""

import os
import socket
import subprocess
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.path.join(ROOT, "bin")
CHAT_PORT = 4242


def start(name, *args):
    return subprocess.Popen(
        [os.path.join(BIN, name), *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )


def wait_for_port(port, timeout=5.0):
    """Waits until something listens on port, without connecting to it
    (a connection would count as the single-client server's one client)."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        listening = []
        for table in ("/proc/net/tcp", "/proc/net/tcp6"):
            with open(table) as f:
                listening += [
                    line.split()[1]
                    for line in f.readlines()[1:]
                    if line.split()[3] == "0A"  # LISTEN
                ]
        if any(addr.endswith(":%04X" % port) for addr in listening):
            return
        time.sleep(0.05)
    raise AssertionError("nothing listening on port %d" % port)


def stop(proc):
    if proc.poll() is None:
        proc.kill()
    out, _ = proc.communicate(timeout=5)
    return out


def recv_some(sock, timeout=2.0):
    sock.settimeout(timeout)
    return sock.recv(4096)


class ShowIp(unittest.TestCase):
    def test_resolves_localhost(self):
        out = subprocess.run(
            [os.path.join(BIN, "showip"), "localhost"],
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("IP addresses for localhost:", out.stdout)
        self.assertTrue(
            "IPv4: 127.0.0.1" in out.stdout or "IPv6: ::1" in out.stdout,
            out.stdout,
        )

    def test_usage_without_hostname(self):
        out = subprocess.run(
            [os.path.join(BIN, "showip")], capture_output=True, text=True
        )
        self.assertEqual(out.returncode, 1)
        self.assertIn("usage", out.stderr)

    def test_unknown_host(self):
        out = subprocess.run(
            [os.path.join(BIN, "showip"), "no-such-host.invalid"],
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(out.returncode, 2)
        self.assertIn("getaddrinfo", out.stderr)


class SimpleServer(unittest.TestCase):
    def test_accepts_one_connection_and_exits(self):
        server = start("simple_server")
        try:
            wait_for_port(8081)
            with socket.create_connection(("127.0.0.1", 8081)):
                server.wait(timeout=5)
        finally:
            out = stop(server)
        self.assertEqual(server.returncode, 0, out)
        self.assertIn("New connection! Socket fd:", out)


class SingleClient(unittest.TestCase):
    def test_client_and_server_exchange_a_message(self):
        server = start("server")
        try:
            wait_for_port(CHAT_PORT)
            client = subprocess.run(
                [os.path.join(BIN, "client"), "hello from the test"],
                capture_output=True, text=True, timeout=10,
            )
            self.assertEqual(client.returncode, 0, client.stdout + client.stderr)
            self.assertIn('Sent full message: "hello from the test"', client.stdout)
            self.assertIn('Message received: "Got your message."', client.stdout)
            # The server handles one client, then exits.
            server.wait(timeout=5)
            out = stop(server)
            self.assertEqual(server.returncode, 0, out)
            self.assertIn('"hello from the test"', out)
            self.assertIn("closed connection", out)
        finally:
            stop(server)

    def test_server_answers_every_message(self):
        server = start("server")
        try:
            wait_for_port(CHAT_PORT)
            with socket.create_connection(("127.0.0.1", CHAT_PORT)) as s:
                for i in range(3):
                    s.sendall(b"message %d" % i)
                    self.assertEqual(recv_some(s), b"Got your message.")
            # Closing the connection ends the server; its output is
            # flushed when it exits.
            server.wait(timeout=5)
        finally:
            out = stop(server)
        self.assertEqual(server.returncode, 0, out)
        self.assertIn('"message 2"', out)


    def test_message_that_fills_the_buffer(self):
        # BUFSIZ is 8192 with glibc. A message that filled the whole buffer
        # used to be terminated one byte past its end.
        server = start("server")
        try:
            wait_for_port(CHAT_PORT)
            with socket.create_connection(("127.0.0.1", CHAT_PORT)) as s:
                s.sendall(b"x" * 8192)
                self.assertEqual(recv_some(s), b"Got your message.")
            server.wait(timeout=5)
        finally:
            out = stop(server)
        self.assertEqual(server.returncode, 0, out)
        self.assertNotIn("AddressSanitizer", out)

    def test_client_reads_a_reply_that_fills_the_buffer(self):
        # A stand-in server sends the client 8192 bytes.
        listener = socket.socket()
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(("127.0.0.1", CHAT_PORT))
        listener.listen(1)
        with listener:
            client = start("client", "hi")
            conn, _ = listener.accept()
            with conn:
                conn.recv(100)
                conn.sendall(b"y" * 8192)
                client.wait(timeout=5)
        out = stop(client)
        self.assertEqual(client.returncode, 0, out)
        self.assertIn('Message received: "yyyy', out)
        self.assertNotIn("AddressSanitizer", out)

    def test_server_prints_closed_once(self):
        server = start("server")
        try:
            wait_for_port(CHAT_PORT)
            with socket.create_connection(("127.0.0.1", CHAT_PORT)) as s:
                s.sendall(b"one")
                recv_some(s)
            server.wait(timeout=5)
        finally:
            out = stop(server)
        self.assertEqual(out.count("closed connection"), 1, out)


class ChatServer:
    """Shared tests for the poll() and select() chat servers."""

    program = None

    def setUp(self):
        self.server = start(self.program)
        wait_for_port(CHAT_PORT)

    def tearDown(self):
        stop(self.server)

    def connect(self):
        s = socket.create_connection(("127.0.0.1", CHAT_PORT))
        # Give the server a moment to accept before the next step.
        time.sleep(0.1)
        return s

    def test_message_goes_to_everyone_else(self):
        a, b, c = self.connect(), self.connect(), self.connect()
        with a, b, c:
            a.sendall(b"hi from a")
            self.assertEqual(recv_some(b), b"hi from a")
            self.assertEqual(recv_some(c), b"hi from a")
            # Not echoed to the sender.
            a.settimeout(0.3)
            with self.assertRaises(socket.timeout):
                a.recv(4096)

    def test_survives_a_client_leaving(self):
        a, b = self.connect(), self.connect()
        a.close()
        time.sleep(0.2)
        with b:
            c = self.connect()
            with c:
                b.sendall(b"still here")
                self.assertEqual(recv_some(c), b"still here")
        self.assertIsNone(self.server.poll())


class PollChat(ChatServer, unittest.TestCase):
    program = "poll_server"


class SelectChat(ChatServer, unittest.TestCase):
    program = "select_server"


if __name__ == "__main__":
    unittest.main()
