"""Ubiquiti mFi in-wall dimmer (mFi-LD), controlled locally over SSH."""

from __future__ import annotations

from homeassistant.const import (
    CONF_HOST,
    CONF_PASSWORD,
    CONF_PORT,
    CONF_USERNAME,
    Platform,
)
from homeassistant.core import HomeAssistant

from .client import MfiClient
from .const import CONF_HOST_KEY
from .coordinator import MfiConfigEntry, MfiCoordinator

PLATFORMS = [Platform.LIGHT, Platform.SELECT, Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: MfiConfigEntry) -> bool:
    """Connect to the switch and add its entities."""
    client = MfiClient(
        entry.data[CONF_HOST],
        entry.data[CONF_USERNAME],
        entry.data[CONF_PASSWORD],
        entry.data[CONF_HOST_KEY],
        entry.data.get(CONF_PORT, 22),
    )
    coordinator = MfiCoordinator(hass, entry, client)
    # Runs on unload and also when setup fails part-way.
    entry.async_on_unload(client.close)
    entry.async_on_unload(coordinator.async_cancel_confirm)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: MfiConfigEntry) -> bool:
    """Remove the entities."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
