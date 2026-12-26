"""Mode setting for the mFi in-wall dimmer."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .client import MfiError
from .coordinator import MfiConfigEntry, MfiCoordinator

PARALLEL_UPDATES = 0

DIMMER = "dimmer"
SWITCH = "switch"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MfiConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the mode setting."""
    async_add_entities([MfiModeSelect(entry.runtime_data)])


class MfiModeSelect(CoordinatorEntity[MfiCoordinator], SelectEntity):
    """Whether the switch dims its load or only turns it on and off."""

    _attr_has_entity_name = True
    _attr_translation_key = "mode"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_options = [DIMMER, SWITCH]

    def __init__(self, coordinator: MfiCoordinator) -> None:
        """Initialize."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.info.mac}_mode"
        self._attr_device_info = coordinator.device_info

    @property
    def current_option(self) -> str:
        """Return the current mode."""
        return DIMMER if self.coordinator.data.dimmable else SWITCH

    async def async_select_option(self, option: str) -> None:
        """Change the mode, keeping the light on or off as it was."""
        try:
            await self.coordinator.async_command(
                self.coordinator.client.set_dimmable(option == DIMMER)
            )
        except MfiError as err:
            raise HomeAssistantError(str(err)) from err
