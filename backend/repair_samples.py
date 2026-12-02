"""Disposable SQLite and DNS fixtures with independent, read-only verification."""

import re
import socketserver
import sqlite3
import subprocess
from collections.abc import Callable
from contextlib import ExitStack, closing
from dataclasses import dataclass
from pathlib import Path
from threading import Thread

HOST = "repair.test."
ADDRESS = "127.0.0.1"
QUESTION = b"\x06repair\x04test\x00\x00\x01\x00\x01"
ANSWER = b"\xc0\x0c\x00\x01\x00\x01\x00\x00\x00\x00\x00\x04\x7f\x00\x00\x01"
SAMPLE_ROW = "saved before the test fault"


@dataclass(frozen=True)
class Sample:
    path: Path
    healthy: bytes
    damaged: bytes
    probe: Callable[[Path], str]

    def read(self) -> tuple[str, bytes]:
        data = self.path.read_bytes()
        if data not in (self.healthy, self.damaged):
            return "unavailable", data
        return self.probe(self.path), data


def sqlite_state(path: Path) -> str:
    try:
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            integrity = db.execute("PRAGMA integrity_check").fetchall()
            row = db.execute("SELECT value FROM fixture WHERE id = 1").fetchone()
    except sqlite3.DatabaseError as error:
        code = getattr(error, "sqlite_errorcode", 0) & 0xff
        return "fault" if code in {sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB} else "unavailable"
    return "verified" if integrity == [("ok",)] and row == (SAMPLE_ROW,) else "unavailable"


def sqlite_sample(directory: Path, resources: ExitStack) -> Sample:
    backup = directory / "backup.sqlite3"
    with closing(sqlite3.connect(backup)) as db, db:
        db.execute("CREATE TABLE fixture(id INTEGER PRIMARY KEY, value TEXT NOT NULL)")
        db.execute("INSERT INTO fixture VALUES (1, ?)", (SAMPLE_ROW,))
    if sqlite_state(backup) != "verified":
        raise ValueError("SQLite backup failed verification")
    healthy = backup.read_bytes()
    damaged = b"\x00" * 16 + healthy[16:]
    path = directory / "test.sqlite3"
    path.write_bytes(damaged)
    return Sample(path, healthy, damaged, sqlite_state)


def start_resolver(resources: ExitStack, answers: bool) -> int:
    class Handler(socketserver.BaseRequestHandler):
        def handle(self):
            query, listener = self.request
            if len(query) != 12 + len(QUESTION) or query[12:] != QUESTION:
                return
            # ID and question come from the probe. This resolver answers one fixture name on loopback.
            header = b"\x84\x00\x00\x01\x00\x01" if answers else b"\x84\x03\x00\x01\x00\x00"
            response = query[:2] + header + b"\x00\x00\x00\x00" + QUESTION
            listener.sendto(response + (ANSWER if answers else b""), self.client_address)

    server = resources.enter_context(socketserver.UDPServer((ADDRESS, 0), Handler))
    thread = Thread(target=server.serve_forever, kwargs={"poll_interval": .05}, daemon=True)
    thread.start()
    resources.callback(thread.join, timeout=1)
    resources.callback(server.shutdown)
    return server.server_address[1]


def dns_sample(directory: Path, resources: ExitStack) -> Sample:
    good = start_resolver(resources, answers=True)
    bad = start_resolver(resources, answers=False)
    healthy, damaged = str(good).encode("ascii"), str(bad).encode("ascii")

    def probe(path: Path) -> str:
        content = path.read_bytes()
        if content not in (healthy, damaged):
            return "unavailable"
        result = subprocess.run(
            ["/usr/bin/dig", "@" + ADDRESS, "-p", content.decode("ascii"), HOST, "A",
             "+noedns", "+norecurse", "+time=1", "+tries=1", "+noall", "+comments", "+answer"],
            cwd=directory, env={"HOME": str(directory), "PATH": "/usr/bin:/bin"},
            capture_output=True, text=True, timeout=3,
        )
        if result.returncode == 0:
            if "status: NOERROR," in result.stdout and re.search(
                rf"(?m)^{re.escape(HOST)}\s+\d+\s+IN\s+A\s+{re.escape(ADDRESS)}\s*$", result.stdout,
            ):
                return "verified"
            if "status: NXDOMAIN," in result.stdout:
                return "fault"
        return "unavailable"

    path = directory / "resolver-port"
    path.write_bytes(damaged)
    return Sample(path, healthy, damaged, probe)
