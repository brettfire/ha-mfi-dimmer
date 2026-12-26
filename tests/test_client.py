import asyncio
import os

import pytest
from homeassistant.exceptions import HomeAssistantError

import custom_components.mfi_dimmer.client as C

from .util import L, add, call, wait


@pytest.fixture
async def c(sw):
    k = C.MfiClient("127.0.0.1", "ubnt", sw.password, port=sw.port)
    yield k
    await k.close()


async def test_drop_before_answer_is_retried(sw, c):
    await c.read()
    sw.cut_before_answer = True
    assert (
        not (await c.turn_off()).is_on and sw.logins == 2 and sw.get("output1") == "0"
    )


async def test_drop_during_poll_never_shows_unavailable(hass, sw):
    await add(hass, sw)
    seen = []
    hass.bus.async_listen(
        "state_changed", lambda e: seen.append(e.data["new_state"].state)
    )
    for _ in range(3):
        sw.cut_before_answer = True
        await wait(hass, lambda: not sw.cut_before_answer)
        await asyncio.sleep(0.3)
    assert "unavailable" not in seen and hass.states.get(L).state == "on"


async def test_silent_switch_times_out_then_recovers(hass, sw, monkeypatch):
    monkeypatch.setattr(C, "COMMAND_TIMEOUT", 0.4)
    await add(hass, sw)
    sw.hang = True
    with pytest.raises(HomeAssistantError):
        await call(hass, "turn_off")
    await wait(hass, lambda: hass.states.get(L).state == "unavailable")
    sw.hang = False
    await wait(hass, lambda: hass.states.get(L).state == "on")


async def test_rejected_command_keeps_connection(sw, c):
    await c.read()
    os.chmod(sw.dir / "power/output1", 0o444)
    with pytest.raises(C.MfiError, match="rejected"):
        await c.turn_off()
    assert (await c.read()).is_on and sw.logins == 1


async def test_cancelled_command_does_not_leak_its_answer(sw, c):
    await c.read()
    t = asyncio.create_task(c.info())
    await asyncio.sleep(0.002)
    t.cancel()
    assert (await c.read()).level == 40


async def test_missing_value_is_an_error_not_a_stale_value(sw, c):
    await c.read()
    (sw.dir / "power/dimmer_value1").unlink()
    with pytest.raises(C.MfiError):
        await c.read(full=True)


async def test_command_never_reads_mode_or_level_back(sw, c):
    await c.read()
    sw.commands.clear()
    await c.turn_on(30)
    await c.turn_off()
    await c.turn_on()
    await c.read()
    assert len(sw.commands) == 4 and not any(
        "dimmer_mode1" in x or "do v=; read" in x and "dimmer_value1;" in x
        for x in sw.commands
    )
    assert (await c.read()).level == 30
