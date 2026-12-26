import asyncssh
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType

from .fakeswitch import MAC, FakeSwitch
from .util import D, add, inp, wait


async def start(hass, ctx="user", **k):
    return await hass.config_entries.flow.async_init(D, context={"source": ctx, **k})


async def submit(hass, r, data):
    return await hass.config_entries.flow.async_configure(r["flow_id"], data)


async def test_add_then_duplicate(hass, sw):
    r = await start(hass)
    assert r["type"] is FlowResultType.FORM and not r["errors"]
    r = await submit(hass, r, inp(sw))
    assert r["type"] is FlowResultType.CREATE_ENTRY, r
    assert r["result"].unique_id == MAC and r["data"]["host_key"].startswith("ssh-rsa ")
    await hass.async_block_till_done()
    r = await submit(hass, await start(hass), inp(sw))
    assert r["reason"] == "already_configured"


async def test_errors_then_recover(hass, sw):
    r = await start(hass)
    r = await submit(hass, r, inp(sw, password="nope"))
    assert r["errors"] == {"base": "invalid_auth"}
    assert "nope" not in str([k.description for k in r["data_schema"].schema])
    r = await submit(hass, r, inp(sw, port=1))
    assert r["errors"] == {"base": "cannot_connect"}
    other = await FakeSwitch(dimmer=False).start()
    r = await submit(hass, r, inp(other))
    assert r["errors"] == {"base": "unsupported"}
    await other.stop()
    r = await submit(hass, r, inp(sw))
    assert r["type"] is FlowResultType.CREATE_ENTRY


async def test_password_change_asks_again(hass, sw):
    e = await add(hass, sw)
    sw.password = "new one"
    sw.cut()
    await wait(hass, lambda: hass.config_entries.flow.async_progress())
    f = hass.config_entries.flow.async_progress()[0]
    assert f["context"]["source"] == "reauth"
    r = await submit(hass, f, inp(sw))
    assert r["reason"] == "reauth_successful", r
    await hass.async_block_till_done()
    assert e.state is config_entries.ConfigEntryState.LOADED


async def test_changed_identity_never_gets_password(hass, sw):
    e = await add(hass, sw)
    await sw.stop()
    n = sw.logins
    sw.key = asyncssh.generate_private_key("ssh-rsa", key_size=2048)
    await sw.start()
    await hass.config_entries.async_reload(e.entry_id)
    await hass.async_block_till_done()
    assert e.state is config_entries.ConfigEntryState.SETUP_ERROR and sw.logins == n
    assert hass.config_entries.flow.async_progress()[0]["context"]["source"] == "reauth"


async def test_reconfigure_after_address_change(hass, sw):
    e = await add(hass, sw)
    await sw.stop()
    sw.port = 0
    await sw.start()
    assert e.data["port"] != sw.port
    r = await start(hass, "reconfigure", entry_id=e.entry_id)
    assert r["type"] is FlowResultType.FORM
    assert sw.password not in str([k.description for k in r["data_schema"].schema])
    r = await submit(hass, r, inp(sw))
    assert r["reason"] == "reconfigure_successful", r
    await hass.async_block_till_done()
    assert (
        e.data["port"] == sw.port and hass.states.get("light.mfi_dimmer").state == "on"
    )


async def test_reconfigure_refuses_other_switch(hass, sw):
    e = await add(hass, sw)
    other = await FakeSwitch().start()
    f = other.dir / "etc/board.inc"
    f.write_text(f.read_text().replace("0418D6000001", "0418D6000002"))
    r = await submit(
        hass, await start(hass, "reconfigure", entry_id=e.entry_id), inp(other)
    )
    assert r["reason"] == "unique_id_mismatch" and e.data["port"] == sw.port
    await other.stop()
