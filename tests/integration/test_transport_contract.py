import asyncio

import pytest

from contracts import HAZARD_TOPIC, TELEMETRY_TOPIC, hazard_key, telemetry_key
from fleet.transport import TransportUnavailable
from fleet.transport.bridge import Bridge
from fleet.transport.pubsub import StandInPubSub
from fleet.transport.zenoh import StandInZenoh
from tests.harness.clock import FakeClock
from tests.harness.real import require_service
from tests.harness.wait import wait_until

BACKENDS = [
    pytest.param("standin", marks=pytest.mark.standin),
    pytest.param("real", marks=pytest.mark.real),
]


@pytest.fixture(params=BACKENDS)
async def zenoh(request):
    if request.param == "standin":
        yield StandInZenoh()
        return
    from fleet.transport.zenoh_real import RealZenoh

    require_service("zenoh router", 7447)
    session = RealZenoh()
    yield session
    await session.close()


@pytest.fixture(params=BACKENDS)
async def pubsub(request):
    if request.param == "standin":
        yield StandInPubSub()
        return
    from fleet.transport.pubsub_real import RealPubSub

    require_service("pubsub emulator", 8085)
    client = RealPubSub()
    yield client
    await client.close()


def collector():
    got = []

    async def handler(*args):
        got.append(args)

    return got, handler


PROBE = b"probe"


async def wait_subscribed(zenoh, key, got):
    """Puts a probe on `key` until it arrives: the subscription is live (instead of a fixed wait)."""

    async def probe():
        await zenoh.put(key, PROBE)
        return any(PROBE in args for args in got)

    await wait_until(probe, interval_s=0.05)


def without_probes(got):
    return [args for args in got if PROBE not in args]


async def test_req071_zenoh_wildcard_subscription_gets_matching_keys(zenoh):
    got, handler = collector()
    await zenoh.subscribe("fleet/*/hazard", handler)
    await wait_subscribed(zenoh, hazard_key("veh-probe"), got)

    await zenoh.put(hazard_key("veh-01"), b"h1")
    await zenoh.put(telemetry_key("veh-01"), b"t1")
    await zenoh.put(hazard_key("veh-02"), b"h2")
    await wait_until(lambda: len(without_probes(got)) >= 2)
    await asyncio.sleep(0.2)  # quiet period: no unexpected extra delivery

    assert without_probes(got) == [("fleet/veh-01/hazard", b"h1"), ("fleet/veh-02/hazard", b"h2")]


async def test_req073_pubsub_delivers_per_topic(pubsub):
    got, handler = collector()
    await pubsub.subscribe(HAZARD_TOPIC, handler)

    await pubsub.publish(HAZARD_TOPIC, b"h")
    await pubsub.publish(TELEMETRY_TOPIC, b"t")
    await wait_until(lambda: got)
    await asyncio.sleep(0.2)  # quiet period: no unexpected extra delivery

    assert got == [(b"h",)]


async def test_req073_bridge_forwards_body_unchanged(zenoh, pubsub):
    telemetry, on_telemetry = collector()
    hazards, on_hazard = collector()
    await pubsub.subscribe(TELEMETRY_TOPIC, on_telemetry)
    await pubsub.subscribe(HAZARD_TOPIC, on_hazard)
    bridge = Bridge(zenoh, pubsub, FakeClock(), buffer_size=10)
    await bridge.start()
    await wait_subscribed(zenoh, telemetry_key("veh-probe"), telemetry)
    body = b'{"msg_id": "6f1c2a3e-0b4d-4e5f-8a9b-1c2d3e4f5a60", "x": 1}'

    await zenoh.put(telemetry_key("veh-03"), body)
    await zenoh.put(hazard_key("veh-03"), b"hz")
    await wait_until(lambda: without_probes(telemetry) and hazards)
    await asyncio.sleep(0.2)  # quiet period: no unexpected extra delivery
    await bridge.stop()

    assert without_probes(telemetry) == [(body,)]
    assert hazards == [(b"hz",)]


@pytest.mark.standin
async def test_req074_standin_can_be_taken_down():
    zenoh = StandInZenoh()
    zenoh.up = False

    with pytest.raises(TransportUnavailable):
        await zenoh.put("fleet/veh-01/telemetry", b"x")


async def test_req074_zenoh_failing_subscriber_does_not_end_subscription(zenoh, caplog):
    """Design patterns rule 2: with RealZenoh, messages after a failing one never arrived."""
    got = []

    async def handler(key, payload):
        got.append((key, payload))
        if payload == b"1":
            raise ValueError("bad message")

    await zenoh.subscribe("fleet/*/hazard", handler)
    await wait_subscribed(zenoh, hazard_key("veh-probe"), got)
    for payload in (b"1", b"2", b"3"):
        await zenoh.put(hazard_key("veh-01"), payload)
    await wait_until(lambda: len(without_probes(got)) >= 3)

    assert [p for _, p in without_probes(got)] == [b"1", b"2", b"3"]
    assert "bad message" in caplog.text


async def test_req074_pubsub_failing_subscriber_does_not_end_subscription(pubsub, caplog):
    got = []

    async def handler(data):
        got.append(data)
        if data == b"1":
            raise ValueError("bad message")

    await pubsub.subscribe(HAZARD_TOPIC, handler)
    for data in (b"1", b"2", b"3"):
        await pubsub.publish(HAZARD_TOPIC, data)
    await wait_until(lambda: len(got) >= 3)

    assert sorted(got) == [b"1", b"2", b"3"]  # real Pub/Sub doesn't promise order
    assert "bad message" in caplog.text
