"""Beam transforms: validate -> quarantine | enrich -> write (spec REQ-100)."""

import json
from dataclasses import dataclass
from pathlib import Path

import apache_beam as beam

from contracts import HazardEvent, Invalid, Message, Telemetry, validate
from fleet.config import FleetConfig
from fleet.pipeline.storage import HazardRow, PipelineStorage

VALID = "valid"
QUARANTINE = "quarantine"
Record = tuple[bytes, int]  # raw message, received_ms


@dataclass(frozen=True)
class Enriched:
    """A valid message plus what the pipeline adds to it (REQ-100)."""

    msg: Message
    vehicle_name: str
    route_id: str
    received_ms: int
    latency_ms: int | None = None  # hazards only


def read_records(source: Path) -> list[Record]:
    """A capture file (JSONL of received_ms + payload) or a directory of one-message JSON files.

    Files carry no receipt time, so their wall_ts stands in for it.
    """
    if source.is_file():
        rows = [json.loads(line) for line in source.read_text().splitlines() if line.strip()]
        return [(r["payload"].encode(), r["received_ms"]) for r in rows]
    records = []
    for path in sorted(source.rglob("*.json")):
        raw = path.read_bytes()
        try:
            received_ms = int(json.loads(raw).get("wall_ts", 0))
        except (ValueError, AttributeError, TypeError):
            received_ms = 0
        records.append((raw, received_ms))
    return records


def read_pubsub(subscription: str, batch: int = 500) -> list[Record]:
    """Drains a Pub/Sub subscription (the emulator in V1); publish time stands in for receipt."""
    from google.cloud import pubsub_v1

    subscriber = pubsub_v1.SubscriberClient()
    records: list[Record] = []
    while True:
        response = subscriber.pull(subscription=subscription, max_messages=batch, timeout=10)
        if not response.received_messages:
            return records
        for received in response.received_messages:
            published = received.message.publish_time
            records.append((received.message.data, int(published.timestamp() * 1000)))
        subscriber.acknowledge(
            subscription=subscription, ack_ids=[r.ack_id for r in response.received_messages]
        )


class ValidateFn(beam.DoFn):
    def __init__(self, cfg: FleetConfig):
        self._known = {v.id for v in cfg.vehicles}

    def process(self, record: Record):
        raw, received_ms = record
        result = validate(raw)
        if not isinstance(result, Invalid) and result.msg.vehicle_id not in self._known:
            result = Invalid(f"vehicle_id: unknown vehicle {result.msg.vehicle_id!r}")
        if isinstance(result, Invalid):
            yield beam.pvalue.TaggedOutput(QUARANTINE, (raw, result.reason, received_ms))
        else:
            yield result.msg, received_ms


class EnrichFn(beam.DoFn):
    def __init__(self, cfg: FleetConfig):
        self._vans = {v.id: (v.name, v.route.id) for v in cfg.vehicles}

    def process(self, item: tuple[Message, int]):
        msg, received_ms = item
        name, route_id = self._vans[msg.vehicle_id]
        latency_ms = received_ms - msg.t0 if isinstance(msg, HazardEvent) else None
        yield Enriched(msg, name, route_id, received_ms, latency_ms)


class WriteFn(beam.DoFn):
    """Telemetry rows, one alert row per detected hazard (clears are not alerts), quarantine rows."""

    def __init__(self, db: str):
        self._db = db

    def setup(self):
        self._storage = PipelineStorage(self._db)

    def teardown(self):
        self._storage.close()

    def process(self, item: Enriched):
        msg = item.msg
        if isinstance(msg, Telemetry):
            # The stored row keeps received_ms with the message, as it did before typing.
            row = msg.to_dict() | {"received_ms": item.received_ms}
            self._storage.add_telemetry(row, item.vehicle_name, item.route_id)
        elif msg.hazard_type != "none":
            self._storage.save_hazard(
                HazardRow(
                    id=msg.msg_id,
                    vehicle_id=msg.vehicle_id,
                    kind="hazard",
                    hazard_type=msg.hazard_type,
                    severity=msg.severity,
                    t0_ms=msg.t0,
                    t1_ms=item.received_ms,
                    lat=msg.lat,
                    lon=msg.lon,
                    opened_ms=item.received_ms,
                )
            )


class WriteQuarantineFn(WriteFn):
    def process(self, item: tuple[bytes, str, int]):
        self._storage.add_quarantine(*item)
