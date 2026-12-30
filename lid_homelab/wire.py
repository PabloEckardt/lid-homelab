"""One request and one answer over the desk's socket: a line of JSON each, and a bundle after it when the line states one.

Design: docs/intent/work/desk/desk-design.md, "A request"
"""
import contextlib
import json
import os
import socket
import time

SOCKET = "/run/lid-homelab/desk.sock"
MAX_LINE = 1024 * 1024
MAX_ANSWER = 256 * 1024 * 1024
MAX_BUNDLE = 512 * 1024 * 1024
PIECE = 256 * 1024
# The form of what another machine's hands and sessions ask, and of the answers. It is counted up with every change of either, so that two machines with
# different versions of the package do not misread each other.
FORM = 2


class Broken(Exception):
    """The other end broke off, took too long or did not keep to the form."""


class Away(Broken):
    """There is no connection to the main machine, and nothing was sent."""


class Cut(Broken):
    """The connection to the main machine broke after a request was on its way, which may have arrived."""


class Refusal(Exception):
    def __init__(self, reasons):
        super().__init__("; ".join(reasons))
        self.reasons = reasons


def receive(conn, size, until):
    """Up to size bytes, by the time `until`."""
    left = until - time.monotonic()
    if left <= 0:
        raise Broken("took too long")
    conn.settimeout(left)
    try:
        return conn.recv(size)
    except TimeoutError:
        raise Broken("took too long") from None
    except (OSError, ValueError) as e:
        raise Broken(str(e) or type(e).__name__) from None


def read_line(conn, limit, most=MAX_LINE):
    """(the line's JSON object, what came after the line) within limit seconds."""
    data, piece, until = bytearray(), b"", time.monotonic() + limit
    while b"\n" not in piece:
        if len(data) > most:
            raise Broken("the line is too long")
        piece = receive(conn, PIECE, until)
        if not piece:
            raise Broken("it broke off")
        data += piece
    line, _, rest = bytes(data).partition(b"\n")
    if len(line) > most:
        raise Broken("the line is too long")
    try:
        doc = json.loads(line)
    except (ValueError, RecursionError):
        raise Broken("the line is not JSON") from None
    if not isinstance(doc, dict):
        raise Broken("the line is not a JSON object")
    return doc, rest


def read_bundle(conn, rest, size, file, limit):
    """Copy size bytes into file; `rest` is what has arrived of them."""
    if len(rest) > size:
        raise Broken("more came than was stated")
    file.write(rest)
    left, until = size - len(rest), time.monotonic() + limit
    while left:
        piece = receive(conn, min(PIECE, left), until)
        if not piece:
            raise Broken("it broke off")
        file.write(piece)
        left -= len(piece)


def send(conn, doc, file=None, limit=600):
    """Send a line, and all of an open file whose length the line states as `bundle`."""
    if file is not None:
        size = file.seek(0, 2)
        file.seek(0)
        doc = {**doc, "bundle": size}
    conn.settimeout(limit)
    try:
        conn.sendall((json.dumps(doc, ensure_ascii=False) + "\n").encode(errors="replace"))
        while file is not None and (piece := file.read(PIECE)):
            conn.sendall(piece)
    except OSError as e:
        raise Broken(str(e)) from None


@contextlib.contextmanager
def at(path, who):
    with socket.socket(socket.AF_UNIX) as conn:
        try:
            conn.connect(str(path))
        except OSError as e:
            raise Broken(f"{who} cannot be reached at {path}: {e.strerror}") from None
        yield conn


# @spec WORK-DESK-015
def ask(verb, bundle=None, into=None, path=SOCKET, who="the desk", **more):
    """Ask the desk, or another that listens at path; or, where path is another machine's way to the main one, the desk there. `bundle` is an open file to
    hand in, `into` one to write an answer's bundle to. Returns what is under `ok`."""
    with at(path, who) if isinstance(path, (str, os.PathLike)) else path.open() as conn:
        cut = None
        try:
            send(conn, {"verb": verb, **more}, bundle)
        except Broken as e:
            cut = e  # a refusal may come before all is sent
        try:
            doc, rest = read_line(conn, 900, MAX_ANSWER)
        except Broken as e:
            raise cut or e from None
        if "ok" not in doc:
            raise Refusal([str(r) for r in doc.get("refused", [f"{who} gave no answer"])])
        if into is not None and doc.get("bundle") is not None:
            read_bundle(conn, rest, doc["bundle"], into, 600)
        return doc["ok"]
