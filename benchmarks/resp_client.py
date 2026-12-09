"""Minimal pipelined RESP2 client (standard library only).

We use this instead of redis-py so the benchmark has no third-party
dependencies inside WSL. It supports exactly what the benchmark needs:
sending many commands in one write (pipelining) and reading the replies.
"""
import socket


def encode(*args):
    """Encode one command as a RESP2 array of bulk strings."""
    out = [b"*%d\r\n" % len(args)]
    for a in args:
        if not isinstance(a, bytes):
            a = str(a).encode()
        out.append(b"$%d\r\n%s\r\n" % (len(a), a))
    return b"".join(out)


class RespError(Exception):
    pass


class RespClient:
    def __init__(self, host="127.0.0.1", port=6379, timeout=60):
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.buf = b""
        self.pos = 0

    def close(self):
        self.sock.close()

    # ---- low-level reading -------------------------------------------------
    def _need(self, n):
        """Make sure at least n unread bytes are buffered."""
        while len(self.buf) - self.pos < n:
            chunk = self.sock.recv(1 << 20)
            if not chunk:
                raise ConnectionError("server closed the connection")
            self.buf = self.buf[self.pos:] + chunk
            self.pos = 0

    def _line(self):
        while True:
            i = self.buf.find(b"\r\n", self.pos)
            if i >= 0:
                line = self.buf[self.pos:i]
                self.pos = i + 2
                return line
            self._need(len(self.buf) - self.pos + 1)

    def read_reply(self):
        line = self._line()
        t, rest = line[:1], line[1:]
        if t == b"+":
            return rest
        if t == b"-":
            return RespError(rest.decode())
        if t == b":":
            return int(rest)
        if t == b"$":
            n = int(rest)
            if n < 0:
                return None
            self._need(n + 2)
            data = self.buf[self.pos:self.pos + n]
            self.pos += n + 2
            return data
        if t == b"*":
            n = int(rest)
            return None if n < 0 else [self.read_reply() for _ in range(n)]
        raise RespError("bad reply type %r" % line)

    # ---- high-level helpers ------------------------------------------------
    def execute(self, *args):
        self.sock.sendall(encode(*args))
        r = self.read_reply()
        if isinstance(r, RespError):
            raise r
        return r

    def pipeline(self, payload, count):
        """Send pre-encoded commands (one bytes blob) and read `count` replies."""
        self.sock.sendall(payload)
        return [self.read_reply() for _ in range(count)]

    def info(self, section=""):
        raw = self.execute("INFO", section) if section else self.execute("INFO")
        out = {}
        for line in raw.decode().splitlines():
            if ":" in line and not line.startswith("#"):
                k, v = line.split(":", 1)
                try:
                    out[k] = float(v) if "." in v else int(v)
                except ValueError:
                    out[k] = v
        return out
