"""The pipeline's own SQLite file (architecture rule 5: each part owns its data).

Same tables and columns the pipeline wrote before, so existing pipeline.db files still read;
it shares no code with the cloud service's storage.
"""

import json
import sqlite3
from dataclasses import astuple, dataclass, fields
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class HazardRow:
    """One detected hazard; the pipeline never resolves, acks or assigns a trip."""

    id: str
    vehicle_id: str
    kind: str
    hazard_type: str
    severity: int
    t0_ms: int
    t1_ms: int
    lat: float
    lon: float
    opened_ms: int
    resolved_ms: None = None
    acked_ms: None = None
    trip: None = None


_COLS = [f.name for f in fields(HazardRow)]


class PipelineStorage:
    def __init__(self, path: str | Path):
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._db.executescript(
            f"""
            CREATE TABLE IF NOT EXISTS telemetry (
                seq INTEGER PRIMARY KEY, msg TEXT NOT NULL, vehicle_name TEXT, route_id TEXT);
            CREATE TABLE IF NOT EXISTS quarantine (
                seq INTEGER PRIMARY KEY, raw BLOB NOT NULL, reason TEXT NOT NULL,
                received_ms INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS alerts ({", ".join(_COLS)}, PRIMARY KEY (id));
            """
        )

    def close(self) -> None:
        self._db.close()

    def add_telemetry(self, msg: dict[str, Any], vehicle_name: str, route_id: str) -> None:
        with self._db:
            self._db.execute(
                "INSERT INTO telemetry (msg, vehicle_name, route_id) VALUES (?, ?, ?)",
                (json.dumps(msg), vehicle_name, route_id),
            )

    def telemetry(self) -> list[dict[str, Any]]:
        rows = self._db.execute("SELECT msg, vehicle_name, route_id FROM telemetry ORDER BY seq")
        return [{**json.loads(m), "vehicle_name": n, "route_id": r} for m, n, r in rows]

    def add_quarantine(self, raw: bytes, reason: str, received_ms: int) -> None:
        with self._db:
            self._db.execute(
                "INSERT INTO quarantine (raw, reason, received_ms) VALUES (?, ?, ?)",
                (raw, reason, received_ms),
            )

    def quarantine(self) -> list[tuple[bytes, str, int]]:
        rows = self._db.execute("SELECT raw, reason, received_ms FROM quarantine ORDER BY seq")
        return [tuple(r) for r in rows]

    def save_hazard(self, row: HazardRow) -> None:
        marks = ", ".join("?" for _ in _COLS)
        with self._db:
            self._db.execute(
                f"INSERT OR REPLACE INTO alerts ({', '.join(_COLS)}) VALUES ({marks})",
                astuple(row),
            )

    def hazards(self) -> list[HazardRow]:
        rows = self._db.execute(
            f"SELECT {', '.join(_COLS)} FROM alerts ORDER BY opened_ms DESC, rowid DESC"
        )
        return [HazardRow(*r) for r in rows]
