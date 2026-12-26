"""The dimmer / on-off mode setting."""

import asyncio

import pytest

from .util import L, add, call

M = "select.mfi_dimmer_mode"


async def choose(hass, option):
    data = {"entity_id": M, "option": option}
    await hass.services.async_call("select", "select_option", data, blocking=True)


@pytest.mark.parametrize("on", [1, 0])
async def test_round_trip_keeps_light_and_level(hass, sw, on):
    sw.set("output1", on)
    await add(hass, sw)
    assert hass.states.get(M).state == "dimmer"
    await choose(hass, "switch")
    assert (sw.get("dimmer_mode1"), sw.get("output1")) == ("switch", str(on))
    assert hass.states.get(L).attributes["supported_color_modes"] == ["onoff"]
    await choose(hass, "dimmer")
    assert (sw.get("dimmer_mode1"), sw.get("output1")) == ("dimmer", str(on))
    assert sw.get("dimmer_value1") == "40"
    assert hass.states.get(L).attributes["supported_color_modes"] == ["brightness"]


async def test_first_change_to_dimmer_is_full_brightness(hass, sw):
    sw.set("dimmer_mode1", " switch")
    sw.set("dimmer_value1", 0)
    await add(hass, sw)
    await choose(hass, "dimmer")
    assert (sw.get("output1"), sw.get("dimmer_value1")) == ("1", "100")


async def test_choosing_the_current_mode_does_nothing(hass, sw):
    await add(hass, sw)
    sw.commands.clear()
    await choose(hass, "dimmer")
    assert not any("> /proc/power/dimmer_mode1" in c for c in sw.commands)
    assert sw.get("output1") == "1"


async def test_undone_mode_change_restores_the_light(hass, sw):
    await add(hass, sw)
    await choose(hass, "switch")
    sw.set("output1", 0)
    await asyncio.sleep(0.7)
    assert sw.get("output1") == "1"
    await call(hass, "turn_off")
    assert sw.get("output1") == "0"
