"""Opt-in local case outcomes used to rank curated troubleshooting steps."""

import hashlib
import json
import os
import sqlite3
from collections import Counter
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path

from backend.diagnostic_explanations import read_finding, sign_finding
from backend.diagnostic_result import Finding
from backend.repair_policy import private_directory, private_file

PURPOSE = "resolution-experience"
FIELDS = "workflow, symptom, observation, step, title, outcome, recorded_at"
SCHEMA = """
CREATE TABLE IF NOT EXISTS cases (
    id TEXT PRIMARY KEY,
    workflow TEXT NOT NULL,
    symptom TEXT NOT NULL,
    observation TEXT NOT NULL,
    step TEXT NOT NULL,
    title TEXT NOT NULL,
    outcome TEXT NOT NULL CHECK (outcome IN ('worked', 'still-failing')),
    recorded_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS cases_similarity ON cases(workflow, symptom, recorded_at);
"""


class DuplicateOutcome(Exception):
    pass


class ExperienceStore:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def connect(self, write: bool):
        try:
            private_directory(self.path.parent, create=write)
            flags = os.O_NOFOLLOW | os.O_NONBLOCK
            if write:
                flags |= os.O_RDWR | os.O_CREAT
            descriptor = os.open(self.path, flags, 0o600)
        except FileNotFoundError:
            if write:
                raise
            yield None
            return
        try:
            private_file(os.fstat(descriptor))
        finally:
            os.close(descriptor)
        uri = self.path.as_uri() + ("?mode=rw" if write else "?mode=ro")
        with closing(sqlite3.connect(uri, uri=True, timeout=2)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA trusted_schema = OFF")
            if write:
                db.executescript(SCHEMA)
            yield db

    def record(self, case: dict, step: str, outcome: str) -> None:
        with self.connect(write=True) as db:
            cursor = db.execute(
                "INSERT INTO cases VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO NOTHING",
                (case["id"], case["workflow"], case["symptom"], case["observation"], step,
                 case["steps"][step], outcome, datetime.now(timezone.utc).isoformat(timespec="seconds")),
            )
            if not cursor.rowcount:
                previous = db.execute("SELECT step, outcome FROM cases WHERE id = ?", (case["id"],)).fetchone()
                if (previous["step"], previous["outcome"]) != (step, outcome):
                    raise DuplicateOutcome

    def similar(self, workflow: str, symptom: str, observation: str) -> list[dict]:
        with self.connect(write=False) as db:
            if db is None:
                return []
            rows = db.execute(
                f"SELECT {FIELDS} FROM cases WHERE workflow = ? AND symptom = ? "
                "ORDER BY observation = ? DESC, rowid DESC LIMIT 50",
                (workflow, symptom, observation),
            )
            return [dict(row) for row in rows]

    def history(self, maximum: int = -1) -> list[dict]:
        with self.connect(write=False) as db:
            if db is None:
                return []
            rows = db.execute(f"SELECT {FIELDS} FROM cases ORDER BY rowid DESC LIMIT ?", (maximum,))
            return [dict(row) for row in rows]


ROOT = Path(__file__).resolve().parents[1]
store = ExperienceStore(ROOT / ".repair-state" / "resolution-experience.sqlite3")


def step_id(title: str) -> str:
    return hashlib.sha256(title.encode("utf-8")).hexdigest()[:16]


def prepare_case(workflow: str, symptom: str, observation: str, steps: list[dict]) -> str:
    details = {"workflow": workflow, "symptom": symptom, "observation": observation,
               "steps": json.dumps({step_id(step["title"]): step["title"] for step in steps})}
    return sign_finding("experience", Finding("Curated troubleshooting guide.", details), purpose=PURPOSE)


def read_case(token: str, workflow: str, symptom: str, step: str) -> dict:
    data = read_finding(token)
    if data.get("purpose") != PURPOSE:
        raise ValueError("Wrong token purpose")
    context = data["finding"]["details"]
    steps = json.loads(context["steps"])
    if (context["workflow"], context["symptom"]) != (workflow, symptom) or step not in steps:
        raise ValueError("The outcome does not match the guide")
    return {**context, "steps": steps, "id": data["nonce"]}


def rank(steps: list[dict], cases: list[dict], observation: str, pinned: int) -> tuple[list[dict], dict]:
    eligible = {step_id(step["title"]) for step in steps}
    exact = [case for case in cases if case["observation"] == observation and case["step"] in eligible]
    counts = Counter((case["step"], case["outcome"]) for case in exact)

    def score(step: dict) -> float:
        key = step_id(step["title"])
        successes, failures = counts[key, "worked"], counts[key, "still-failing"]
        return (successes + 1) / (successes + failures + 2) if successes + failures >= 2 else .5

    ordered = [*steps[:pinned], *sorted(steps[pinned:], key=score, reverse=True)]
    by_step = []
    for step in ordered:
        key = step_id(step["title"])
        successes, failures = counts[key, "worked"], counts[key, "still-failing"]
        if successes or failures:
            by_step.append({"title": step["title"], "worked": successes, "still_failing": failures})
    return ordered, {"similar": len(cases), "matching": len(exact), "reranked": ordered != steps, "steps": by_step}
