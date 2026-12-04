from pathlib import Path

import httpx
import pytest

from fleet.config import load_config
from fleet.demo.wiring import DemoOptions, build_demo
from tests.harness.routes import fixture_polyline
from tests.harness.server import free_port
from tests.harness.wait import wait_until

pytestmark = pytest.mark.standin
CFG = load_config(Path(__file__).resolve().parents[2] / "config" / "fleet.yaml")
ROUTES = {rid: fixture_polyline(rid) for rid in CFG.routes}


async def dashboard_page(http):
    """The dashboard's page, once the server answers."""

    async def get():
        try:
            return await http.get("/")
        except httpx.ConnectError:
            return None

    return await wait_until(get, timeout_s=5.0, interval_s=0.05)


async def reported_snapshot(http):
    """The dashboard snapshot once every van has reported, else None."""
    snapshot = (await http.get("/api/snapshot")).json()
    return (
        snapshot if all(v["speed_kmh"] is not None for v in snapshot["vehicles"].values()) else None
    )


async def test_req120_demo_starts_serves_dashboard_and_vans_report(tmp_path):
    port = free_port()
    demo = await build_demo(
        CFG, ROUTES, DemoOptions(port=port, time_scale=10.0, seed=42, db=tmp_path / "f.db")
    )
    await demo.start()
    try:
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}") as http:
            page = await dashboard_page(http)
            snapshot = await wait_until(lambda: reported_snapshot(http))
    finally:
        await demo.stop()

    assert page.status_code == 200
    assert all(v["speed_kmh"] is not None for v in snapshot["vehicles"].values())


async def test_req143_no_vans_serves_the_dashboard_without_vehicles(tmp_path):
    port = free_port()
    demo = await build_demo(CFG, ROUTES, DemoOptions(port=port, db=tmp_path / "f.db", vans=False))
    await demo.start()
    try:
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}") as http:
            page = await dashboard_page(http)
    finally:
        await demo.stop()

    assert page.status_code == 200
    assert demo.sims == {} and demo.publishers == {}


async def test_req120_capture_writes_received_messages(tmp_path):
    capture = tmp_path / "capture.jsonl"
    demo = await build_demo(
        CFG, ROUTES, DemoOptions(port=free_port(), db=tmp_path / "f.db", capture=capture)
    )
    await demo.start()
    await wait_until(lambda: len(capture.read_text().splitlines()) >= 3)
    await demo.stop()

    lines = capture.read_text().splitlines()
    assert len(lines) >= 3 and '"received_ms"' in lines[0]
