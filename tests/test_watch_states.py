"""watch_states (SDK 0.32.0): each light the bridge's event stream names, as the entity id discovery gives it."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from device_families.hue import protocol as proto  # noqa: E402

LIGHTS = {"1": {"name": "Kitchen Pendant"}, "3": {"name": "Desk Lamp"}}


def data(*events):
    return "data: " + json.dumps(list(events))


def update(*items):
    return {"type": "update", "data": list(items)}


def _watch(monkeypatch, streams, want, lights=LIGHTS):
    monkeypatch.setattr(proto, "_WATCH_RETRY_SECONDS", 0)
    p = proto.HueProtocol()
    monkeypatch.setattr(p, "_bridge_ip", lambda: "10.0.0.9")
    monkeypatch.setattr(p, "_username", lambda: "appkey")
    reads = []

    async def entity_ids(bridge_ip, username):
        reads.append(1)
        return {lid: proto._slugify(d["name"]) for lid, d in lights.items()}

    plays = iter(streams)

    async def lines(bridge_ip, username):
        for line in next(plays):
            yield line

    monkeypatch.setattr(p, "_entity_ids", entity_ids)
    monkeypatch.setattr(p, "_event_lines", lines)

    async def run():
        got = []
        gen = p.watch_states()
        async for entity_id in gen:
            got.append(entity_id)
            if len(got) == want:
                await gen.aclose()
        return got

    return asyncio.run(asyncio.wait_for(run(), 5)), reads


def test_each_light_an_event_names(monkeypatch):
    got, _ = _watch(monkeypatch, [[
        ": hi",
        "id: 1700000000:0",
        data(update({"type": "light", "id_v1": "/lights/3", "on": {"on": True}},
                    {"type": "zigbee_connectivity", "id_v1": "/lights/3", "status": "connected"})),
        "",
        data(update({"type": "grouped_light", "id_v1": "/groups/0", "on": {"on": True}})),
        data(update({"type": "light", "id_v1": "/lights/1", "dimming": {"brightness": 40.0}})),
        "data: not json",
    ]], want=2)
    assert got == ["desk_lamp", "kitchen_pendant"]  # one per light per message; rooms don't count


def test_a_new_light_reads_the_names_again_and_a_drop_reconnects(monkeypatch):
    lights = dict(LIGHTS)
    first = [data(update({"type": "light", "id_v1": "/lights/1", "on": {"on": False}}))]
    second = [data({"type": "add", "data": [{"type": "light", "id_v1": "/lights/7"}]})]

    def add_light():
        lights["7"] = {"name": "Porch"}
        return second

    streams = iter([first, None])

    class Plays:
        def __iter__(self):
            return self

        def __next__(self):
            s = next(streams)
            return add_light() if s is None else s

    got, reads = _watch(monkeypatch, Plays(), want=2, lights=lights)
    assert got == ["kitchen_pendant", "porch"]
    assert len(reads) == 3  # first connect, the reconnect, the unknown light
