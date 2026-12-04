"""R4: an injected brake must reach the detector even when its twin subscription lags (REQ-121 AC1)."""

import asyncio
from pathlib import Path

import pytest

from fleet.config import load_config
from fleet.demo.inject import inject_hazards
from fleet.demo.report import latency_report
from fleet.demo.wiring import DemoOptions, StandInAdapters, build_demo
from fleet.vehicle import signals
from fleet.vehicle.twin import InMemoryTwin
from tests.harness.routes import fixture_polyline
from tests.harness.server import free_port
from tests.harness.wait import wait_until

pytestmark = pytest.mark.standin
CFG = load_config(Path(__file__).resolve().parents[2] / "config" / "fleet.yaml")
ROUTES = {rid: fixture_polyline(rid) for rid in CFG.routes}
LAG_S = 0.03  # 3 simulator ticks at 10x: a subscriber this far behind sees only the latest values


class LaggingTwin(InMemoryTwin):
    """Delivers only the latest value per signal every LAG_S, as a lagging Kuksa subscriber sees."""

    def __init__(self):
        super().__init__(signals.ALL)
        self._pending: list[tuple[set[str], dict]] = []
        self._tasks: list[asyncio.Task] = []

    async def set(self, values):
        self._check(values)
        self._values.update(values)
        for paths, pending in self._pending:
            pending.update({p: v for p, v in values.items() if p in paths})

    async def subscribe(self, paths, on_change):
        self._check(paths)
        pending: dict = {}
        self._pending.append((set(paths), pending))

        async def flush():
            while True:
                await asyncio.sleep(LAG_S)
                if pending:
                    batch = dict(pending)
                    pending.clear()
                    await on_change(batch)

        self._tasks.append(asyncio.create_task(flush()))

    async def close(self):
        for task in self._tasks:
            task.cancel()


class LaggingAdapters(StandInAdapters):
    """Stand-ins, except each van's twin lags like a busy Kuksa subscriber."""

    async def twin(self, index):
        return LaggingTwin()


async def test_req121_injected_brakes_all_alert_when_the_detector_lags(tmp_path):
    opts = DemoOptions(port=free_port(), time_scale=10.0, db=tmp_path / "f.db")
    demo = await build_demo(CFG, ROUTES, opts, adapters=LaggingAdapters())
    await demo.start()
    try:
        # Start braking only once the demo is fully up: the dashboard server shares this event
        # loop, and its startup can stall the simulators long enough to swallow a brake.
        await wait_until(
            lambda: (
                demo.server.started
                and all(
                    v["speed_kmh"] is not None
                    for v in demo.service.views.snapshot()["vehicles"].values()
                )
            )
        )
        injections = await inject_hazards(demo, 20)
        # Read the report once, after all alerts are in: one consistent snapshot (rule 3).
        report = await wait_until(
            lambda: (r := latency_report(demo, injections)).injected_alerts == 20 and r,
            describe=lambda: latency_report(demo, injections).text,
        )
    finally:
        await demo.stop()

    assert report.injected_alerts == 20, report.text
    assert report.passed, report.text
