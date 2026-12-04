from dataclasses import dataclass

from fleet.cloud.analytics import LatencyStats, latency_stats
from fleet.cloud.service import LATENCY_TARGET_MS
from fleet.cloud.storage import Alert
from fleet.demo.inject import Injection
from fleet.demo.wiring import Demo


@dataclass(frozen=True)
class LatencyReport:
    stats: LatencyStats
    injected_alerts: int
    expected: int
    passed: bool
    text: str


def _match(injections: list[Injection], alerts: list[Alert]) -> list[Alert]:
    """Pairs each injection with the critical harsh-braking alert carrying the t0 its detector
    stamped (REQ-121 AC1, AC2). A natural brake has its own t0, so it can't top up a lost one."""
    by_t0 = {
        (a.vehicle_id, a.t0_ms): a
        for a in alerts
        if a.hazard_type == "harsh_braking" and a.severity == 3
    }
    return [by_t0[(i.vehicle_id, i.t0_ms)] for i in injections if (i.vehicle_id, i.t0_ms) in by_t0]


def latency_report(demo: Demo, injections: list[Injection]) -> LatencyReport:
    matched = _match(injections, demo.storage.alerts(include_resolved=True))
    stats = latency_stats([a.t1_ms - a.t0_ms for a in matched])
    expected = len(injections)
    passed = (
        len(matched) == expected and stats.p95_ms is not None and stats.p95_ms < LATENCY_TARGET_MS
    )
    text = (
        f"injected hazards: {expected}, alerts received: {len(matched)}\n"
        f"latency ms: median {stats.median_ms}  p95 {stats.p95_ms}  max {stats.max_ms}\n"
        f"target p95 < {LATENCY_TARGET_MS} ms: {'PASS' if passed else 'FAIL'}"
    )
    return LatencyReport(stats, len(matched), expected, passed, text)
