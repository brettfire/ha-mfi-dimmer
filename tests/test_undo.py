import asyncio

import pytest

from .util import L, add, call


@pytest.mark.parametrize("times", [1, 2])
async def test_undone_command_is_repeated(hass, sw, times):
    await add(hass, sw)
    sw.undo = times
    await call(hass, "turn_off")
    await asyncio.sleep(0.15)
    assert sw.get("output1") == "1"
    await asyncio.sleep(1.1)
    assert sw.get("output1") == "0" and hass.states.get(L).state == "off"


async def test_undone_on_keeps_new_level(hass, sw):
    sw.set("output1", 0)
    await add(hass, sw)
    sw.undo = 1
    await call(hass, "turn_on", brightness_pct=70)
    await asyncio.sleep(0.6)
    assert (sw.get("output1"), sw.get("dimmer_value1")) == ("1", "70")


async def test_newer_command_wins(hass, sw):
    await add(hass, sw)
    for gap in (0, 0.1, 0.28, 0.3, 0.31, 0.35):
        await call(hass, "turn_off")
        await asyncio.sleep(gap)
        await call(hass, "turn_on")
        await asyncio.sleep(0.5)
        assert sw.get("output1") == "1", gap
    assert sw.logins == 1


async def test_wall_press_after_the_check_is_respected(hass, sw):
    await add(hass, sw)
    await call(hass, "turn_off")
    await asyncio.sleep(0.5)
    sw.set("output1", 1)
    await asyncio.sleep(2.2)
    assert sw.get("output1") == "1" and hass.states.get(L).state == "on"


async def test_unload_with_check_pending(hass, sw):
    e = await add(hass, sw)
    await call(hass, "turn_off")
    assert await hass.config_entries.async_unload(e.entry_id)
    await asyncio.sleep(0.5)
    assert all(c.is_closed() for c in sw.conns)
