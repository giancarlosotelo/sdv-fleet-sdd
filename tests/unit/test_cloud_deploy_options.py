import pytest

from fleet.demo.__main__ import parse
from fleet.transport import pubsub_real

pytestmark = pytest.mark.standin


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
