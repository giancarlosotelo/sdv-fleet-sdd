from pathlib import Path

import pytest

from fleet.config import load_config
from fleet.demo.__main__ import adapters_for, parse
from fleet.demo.wiring import DemoOptions, build_demo
from fleet.transport import pubsub_real
from fleet.transport.zenoh import StandInZenoh
from fleet.vehicle.twin import InMemoryTwin
from tests.harness.routes import fixture_polyline

pytestmark = pytest.mark.standin
ROOT = Path(__file__).resolve().parents[2]


class FakeClient:
    def __init__(self, **_):
        pass


@pytest.fixture
def env(monkeypatch):
    environ: dict[str, str] = {}
    monkeypatch.setattr(pubsub_real.os, "environ", environ)
    monkeypatch.setattr(pubsub_real.pubsub_v1, "PublisherClient", FakeClient)
    monkeypatch.setattr(pubsub_real.pubsub_v1, "SubscriberClient", FakeClient)
    return environ


def test_req143_pubsub_defaults_to_the_emulator(env):
    client = pubsub_real.RealPubSub()

    assert client._project == "fleet-local"
    assert env["PUBSUB_EMULATOR_HOST"] == "127.0.0.1:8085"


def test_req143_pubsub_uses_the_configured_cloud_project(env):
    env["FLEET_PUBSUB_PROJECT"] = "sdv-prod"

    client = pubsub_real.RealPubSub()

    assert client._project == "sdv-prod"
    assert "PUBSUB_EMULATOR_HOST" not in env


def test_req143_demo_runs_vans_unless_no_vans_is_given():
    assert parse([]).vans is True
    assert parse(["--no-vans"]).vans is False


def test_req143_dashboard_binds_localhost_unless_host_is_given():
    assert parse([]).host == "127.0.0.1"
    assert parse(["--host", "0.0.0.0"]).host == "0.0.0.0"


async def test_req143_demo_server_binds_the_given_host(tmp_path):
    cfg = load_config(ROOT / "config" / "fleet.yaml")
    routes = {rid: fixture_polyline(rid) for rid in cfg.routes}
    opts = DemoOptions(host="0.0.0.0", vans=False, db=tmp_path / "f.db")

    demo = await build_demo(cfg, routes, opts)
    demo.storage.close()

    assert demo.server.config.host == "0.0.0.0"


async def test_req143_each_real_flag_swaps_only_its_adapter(env):
    """The cloud image runs --no-vans --real-pubsub: real Pub/Sub, stand-in Zenoh."""
    adapters = adapters_for(parse(["--no-vans", "--real-pubsub"]))

    assert isinstance(adapters.pubsub(), pubsub_real.RealPubSub)
    assert isinstance(adapters.zenoh(), StandInZenoh)
    assert isinstance(await adapters.twin(0), InMemoryTwin)
