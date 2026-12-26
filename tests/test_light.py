import asyncio

import pytest
from homeassistant.exceptions import HomeAssistantError

import custom_components.mfi_dimmer.client as C
from custom_components.mfi_dimmer.client import MfiError, parse_state

from .util import L, P, add, call, wait


async def test_state_and_control(hass, sw):
    await add(hass, sw)
    s = hass.states.get(L)
    assert (
        s.state == "on"
        and s.attributes["color_mode"] == "brightness"
        and round(s.attributes["brightness"] / 2.55) == 40
    )
    assert hass.states.get(P).state == "2.9"
    await call(hass, "turn_off")
    assert sw.get("output1") == "0" and hass.states.get(L).state == "off"
    await call(hass, "turn_on")
    assert (sw.get("output1"), sw.get("dimmer_value1")) == (
        "1",
        "40",
    ) and hass.states.get(L).state == "on"
    assert sw.logins == 1


async def test_every_level_round_trips(hass, sw):
    await add(hass, sw)
    for pct in (1, 2, 25, 50, 99, 100):
        await call(hass, "turn_on", brightness_pct=pct)
        assert sw.get("dimmer_value1") == str(pct), pct
    await call(hass, "turn_on", brightness=1)
    assert sw.get("dimmer_value1") == "1"
    await call(hass, "turn_on", brightness=0)
    assert sw.get("output1") == "0"


async def test_on_from_zero_is_visible(hass, sw):
    sw.set("dimmer_value1", 0)
    sw.set("output1", 0)
    await add(hass, sw)
    await call(hass, "turn_on")
    assert sw.get("dimmer_value1") == "100"


async def test_wall_press_and_mode(hass, sw, monkeypatch):
    monkeypatch.setattr(C, "DETAIL_INTERVAL", 2)
    await add(hass, sw)
    sw.set("output1", 0)
    await wait(hass, lambda: hass.states.get(L).state == "off")
    sw.set("dimmer_mode1", " switch")
    await wait(
        hass,
        lambda: hass.states.get(L).attributes["supported_color_modes"] == ["onoff"],
    )
    await call(hass, "turn_on")
    assert sw.get("output1") == "1" and sw.get("dimmer_value1") == "40"


async def test_dropped_connection_recovers_in_one_command(hass, sw):
    await add(hass, sw)
    sw.cut()
    await call(hass, "turn_off")
    assert sw.get("output1") == "0" and sw.logins == 2


async def test_offline_then_back(hass, sw):
    await add(hass, sw)
    await sw.stop()
    with pytest.raises(HomeAssistantError):
        await call(hass, "turn_off")
    await wait(hass, lambda: hass.states.get(L).state == "unavailable")
    await sw.start()
    await wait(hass, lambda: hass.states.get(L).state == "on")


async def test_slider_burst_ends_on_last_value(hass, sw):
    await add(hass, sw)
    await asyncio.gather(
        *(call(hass, "turn_on", brightness_pct=p) for p in range(5, 100, 5))
    )
    assert sw.get("dimmer_value1") == "95" and sw.logins == 1


async def test_unload_closes_connection(hass, sw):
    e = await add(hass, sw)
    assert await hass.config_entries.async_unload(e.entry_id)
    await asyncio.sleep(0.2)
    assert all(c.is_closed() for c in sw.conns)


@pytest.mark.parametrize(
    "bad",
    ["", "1\n2.9\ndimmer", "x\n2.9\ndimmer\n40", "1\n2.9\ndimmer\n40\n5", "1\n2.9"],
)
def test_bad_answers(bad):
    with pytest.raises(MfiError):
        parse_state(bad)


async def test_level_changed_at_wall_and_mostly_quick_reads(hass, sw, monkeypatch):
    monkeypatch.setattr(C, "DETAIL_INTERVAL", 4)
    await add(hass, sw)
    sw.commands.clear()
    sw.set("dimmer_value1", 75)
    await wait(
        hass, lambda: round(hass.states.get(L).attributes["brightness"] / 2.55) == 75
    )
    full = sum("dimmer_value1" in c for c in sw.commands)
    assert full == 1 and len(sw.commands) >= 3, sw.commands
