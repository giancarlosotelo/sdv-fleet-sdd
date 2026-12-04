from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from fleet.demo.wiring import Demo
from fleet.vehicle import signals

INJECTED_DECEL_MS2 = 7.5
# Minimum hold in sim time (100 ms wall at 10x). Written through the simulator, the only ACCEL
# writer, so its next tick can't overwrite the brake before a lagging detector reads it (R4).
INJECTED_HOLD_S = 1.0
# The brake is then held until the van's detector reports it, at most this long (REQ-121 AC2).
DETECT_TIMEOUT_S = 5.0
POLL_S = 0.01
HAZARD = [signals.HAZARD_TYPE, signals.HAZARD_SEVERITY, signals.HAZARD_T0]


@dataclass(frozen=True)
class Injection:
    vehicle_id: str
    at_ms: int
    t0_ms: int | None  # the t0 the van's detector stamped on this brake; None if it never did


async def _poll(demo: Demo, check: Callable[[], Awaitable[object]], timeout_s: float) -> object:
    """check()'s first truthy result, or None after timeout_s on the demo's clock."""
    waited = 0.0
    while waited < timeout_s:
        result = await check()
        if result:
            return result
        await demo.clock.sleep(POLL_S)
        waited += POLL_S
    return None


async def _not_critical(demo: Demo, vehicle_id: str) -> None:
    """A critical hazard already in place would mask the injected one (same severity, no change)."""
    twin = demo.twins[vehicle_id]

    async def calm() -> bool:
        return (await twin.get([signals.HAZARD_SEVERITY]))[signals.HAZARD_SEVERITY] < 3

    await _poll(demo, calm, 5.0)


async def _brake_until_detected(demo: Demo, vehicle_id: str, at_ms: int) -> int | None:
    """Brakes and keeps braking until the detector reports this brake; returns its t0."""
    sim, twin = demo.sims[vehicle_id], demo.twins[vehicle_id]

    async def detected() -> int | None:
        now = await twin.get(HAZARD)
        t0 = now[signals.HAZARD_T0]
        is_brake = now[signals.HAZARD_TYPE] == "harsh_braking" and now[signals.HAZARD_SEVERITY] == 3
        return t0 if is_brake and (t0 or 0) >= at_ms else None

    brake = sim.inject_brake(INJECTED_DECEL_MS2, INJECTED_HOLD_S, until_released=True)
    try:
        return await _poll(demo, detected, DETECT_TIMEOUT_S)
    finally:
        brake.release()


async def inject_hazards(demo: Demo, n: int, spacing_s: float = 0.3) -> list[Injection]:
    """Brakes n times through the vans' simulators into their twins, round-robin (spec REQ-121)."""
    vehicles, injections = list(demo.twins), []
    for i in range(n):
        vid = vehicles[i % len(vehicles)]
        await _not_critical(demo, vid)
        at_ms = demo.clock.now_ms()
        injections.append(Injection(vid, at_ms, await _brake_until_detected(demo, vid, at_ms)))
        await demo.clock.sleep(spacing_s)
    return injections
