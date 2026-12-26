import asyncio
import time

from pytest_homeassistant_custom_component.common import MockConfigEntry

from .fakeswitch import MAC

D = "mfi_dimmer"
L = "light.mfi_dimmer"
P = "sensor.mfi_dimmer_power"


def inp(sw, **k):
    return {
        "host": "127.0.0.1",
        "username": "ubnt",
        "password": sw.password,
        "port": sw.port,
        **k,
    }


async def add(hass, sw):
    key = sw.key.export_public_key("openssh").decode().strip()
    e = MockConfigEntry(
        domain=D, title="mFi Dimmer", unique_id=MAC, data={**inp(sw), "host_key": key}
    )
    e.add_to_hass(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    return e


async def wait(hass, cond, timeout=12):
    end = time.monotonic() + timeout
    while not cond():
        assert time.monotonic() < end, "timed out"
        await asyncio.sleep(0.05)


async def call(hass, svc, **k):
    await hass.services.async_call("light", svc, {"entity_id": L, **k}, blocking=True)
