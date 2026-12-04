from dataclasses import replace
from pathlib import Path

import pytest

from contracts import HAZARD_TOPIC, TELEMETRY_TOPIC
from fleet.config import load_config
from fleet.demo.wiring import DemoOptions, build_demo
from tests.harness.routes import fixture_polyline
from tests.harness.server import free_port
from tests.harness.wait import wait_until

pytestmark = pytest.mark.standin
CFG = load_config(Path(__file__).resolve().parents[2] / "config" / "fleet.yaml")
# 2.5 s instead of 10 s keeps this e2e fast but stays clear of the 1 s telemetry period;
# the exact 10 s timing is covered with a fake clock in unit tests.
FAST = replace(CFG, cloud=replace(CFG.cloud, offline_timeout_s=2.5))
ROUTES = {rid: fixture_polyline(rid) for rid in CFG.routes}


@pytest.fixture
async def demo(tmp_path):
    demo = await build_demo(FAST, ROUTES, DemoOptions(port=free_port(), db=tmp_path / "f.db"))
    await demo.start()
    await wait_until(lambda: all_reported(demo))
    yield demo
    await demo.stop()


def all_reported(demo):
    return all(
        v["odometer_km"] is not None for v in demo.service.views.snapshot()["vehicles"].values()
    )


def offline_alerts(demo, vid=None, resolved=None):
    return [
        a
        for a in demo.storage.alerts(include_resolved=True)
        if a.kind == "offline"
        and (vid is None or a.vehicle_id == vid)
        and (resolved is None or (a.resolved_ms is not None) == resolved)
    ]


async def test_req131_malformed_messages_are_quarantined_and_service_keeps_running(demo):
    pubsub = demo.service_pubsub
    for raw in (b"garbage", b'{"kind": "telemetry"}', b"[1, 2]"):
        await pubsub.publish(TELEMETRY_TOPIC, raw)
    await pubsub.publish(HAZARD_TOPIC, b'{"kind": "hazard", "vehicle_id": "veh-99"}')
    before = demo.service.views.snapshot()["vehicles"]["veh-01"]["odometer_km"]
    await wait_until(
        lambda: (
            demo.service.rejected >= 4
            and demo.service.views.snapshot()["vehicles"]["veh-01"]["odometer_km"] > before
        )
    )

    assert demo.service.rejected == 4
    assert len(demo.storage.quarantine()) == 4
    assert demo.service.views.snapshot()["vehicles"]["veh-01"]["odometer_km"] > before


async def test_req131_silent_van_goes_offline_then_recovers(demo):
    await demo.publishers["veh-03"].stop()
    stopped_ms = demo.clock.now_ms()
    await wait_until(lambda: offline_alerts(demo, "veh-03"), timeout_s=6.0)

    [alert] = offline_alerts(demo, "veh-03")
    assert 2500 <= alert.opened_ms - stopped_ms <= 3700
    assert demo.service.views.snapshot()["vehicles"]["veh-03"]["online"] is False
    assert offline_alerts(demo, "veh-01") == []

    demo.publishers["veh-03"].run_in_background()
    await wait_until(lambda: offline_alerts(demo, "veh-03", resolved=True), timeout_s=3.0)
    assert demo.service.views.snapshot()["vehicles"]["veh-03"]["online"] is True


@pytest.mark.parametrize("broker", ["zenoh", "pubsub"])
async def test_req131_broker_outage_buffers_then_drains(demo, broker):
    target = demo.vehicle_zenoh if broker == "zenoh" else demo.service_pubsub
    target.up = False
    await wait_until(lambda: len(offline_alerts(demo)) >= 3, timeout_s=8.0)
    during = offline_alerts(demo)
    target.up = True
    outboxes = [p.outbox for p in demo.publishers.values()] + [demo.bridge.outbox]
    # retry backoff tops out at 8 s
    await wait_until(
        lambda: all(o.pending == 0 for o in outboxes) and not offline_alerts(demo, resolved=False),
        timeout_s=10.0,
        interval_s=0.1,
    )

    assert len(during) == 3
    assert all(o.pending == 0 for o in outboxes)
    assert offline_alerts(demo, resolved=False) == []
    assert all(not t.done() for t in demo.tasks)
