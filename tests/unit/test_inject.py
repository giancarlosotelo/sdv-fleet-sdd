"""REQ-121 AC2: an injected brake is held until the van's detector has reported it."""

import asyncio
from types import SimpleNamespace

import pytest

from fleet.demo.inject import inject_hazards
from fleet.vehicle import signals
from fleet.vehicle.twin import InMemoryTwin
from tests.harness.clock import FakeClock

pytestmark = pytest.mark.standin


class BrakeRecorder:
    """Simulator stand-in: records whether it is still told to brake."""

    def __init__(self):
        self.braking = False

    def inject_brake(self, decel_ms2, hold_s, until_released=False):
        self.braking = True
        return self

    def release(self):
        self.braking = False


async def _demo():
    twin = InMemoryTwin(signals.ALL)
    await twin.set({signals.HAZARD_TYPE: "none", signals.HAZARD_SEVERITY: 0, signals.HAZARD_T0: 0})
    sim = BrakeRecorder()
    return (
        SimpleNamespace(clock=FakeClock(), twins={"veh-01": twin}, sims={"veh-01": sim}),
        sim,
        twin,
    )


async def test_req121_brake_is_held_until_a_late_detector_reports_it():
    demo, sim, twin = await _demo()
    braking_when_seen = []

    async def late_detector():
        while not sim.braking:
            await asyncio.sleep(0)
        await demo.clock.sleep(0.5)  # past the old 1 s sim hold (0.1 s wall) and 250 ms window
        braking_when_seen.append(sim.braking)
        await twin.set(
            {
                signals.HAZARD_TYPE: "harsh_braking",
                signals.HAZARD_SEVERITY: 3,
                signals.HAZARD_T0: demo.clock.now_ms(),
            }
        )

    detector = asyncio.create_task(late_detector())
    [injection] = await inject_hazards(demo, 1)
    await detector

    assert braking_when_seen == [True]
    assert not sim.braking
    assert injection.t0_ms == (await twin.get([signals.HAZARD_T0]))[signals.HAZARD_T0]


async def test_req121_brake_no_detector_reports_is_released_and_lost():
    demo, sim, _ = await _demo()

    [injection] = await inject_hazards(demo, 1)

    assert not sim.braking
    assert injection.t0_ms is None
