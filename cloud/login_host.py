#!/usr/bin/python3
"""One Chrome native message, delivered over a local, user-only socket."""
import json
import socket
import struct
import sys

SOCKET = "/run/wechat-login/notify.sock"
LIMIT = 360000


def main():
    length, = struct.unpack("=I", sys.stdin.buffer.read(4))
    if not 0 < length <= LIMIT:
        return
    raw = sys.stdin.buffer.read(length)
    try:
        with socket.socket(socket.AF_UNIX) as conn:
            conn.settimeout(40)
            conn.connect(SOCKET)
            conn.sendall(raw)
            conn.shutdown(socket.SHUT_WR)
            reply = conn.makefile("rb").read(1024)
            json.loads(reply)
    except (OSError, ValueError):
        reply = b'{"action":"unavailable","wait":60}'
    sys.stdout.buffer.write(struct.pack("=I", len(reply)) + reply)


if __name__ == "__main__":
    main()
