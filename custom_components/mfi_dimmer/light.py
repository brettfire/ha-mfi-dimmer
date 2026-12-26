"""Light entity for the mFi in-wall dimmer."""

from __future__ import annotations

from typing import Any

from homeassistant.components.light import ATTR_BRIGHTNESS, ColorMode, LightEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util.color import brightness_to_value, value_to_brightness

from .client import MfiError
from .coordinator import MfiConfigEntry, MfiCoordinator

LEVELS = (1, 100)
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MfiConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the light."""
    async_add_entities([MfiLight(entry.runtime_data)])


class MfiLight(CoordinatorEntity[MfiCoordinator], LightEntity):
    """The light wired to the switch."""

    _attr_has_entity_name = True
    _attr_name = None

    def __init__(self, coordinator: MfiCoordinator) -> None:
        """Initialize."""
        super().__init__(coordinator)
        self._attr_unique_id = coordinator.info.mac
        self._attr_device_info = coordinator.device_info

    @property
    def color_mode(self) -> ColorMode:
        """Dimming exists only while the switch itself is in dimmer mode."""
        return (
            ColorMode.BRIGHTNESS if self.coordinator.data.dimmable else ColorMode.ONOFF
        )

    @property
    def supported_color_modes(self) -> set[ColorMode]:
        """Follow the mode set on the switch."""
        return {self.color_mode}

    @property
    def is_on(self) -> bool:
        """Return whether the light is on."""
        return self.coordinator.data.is_on

    @property
    def brightness(self) -> int | None:
        """Return the brightness from 1 to 255."""
        state = self.coordinator.data
        if not state.dimmable or state.level == 0:
            return None
        return value_to_brightness(LEVELS, state.level)

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn on, at the given brightness or the last one used."""
        state = self.coordinator.data
        level = None
        if state.dimmable:
            if ATTR_BRIGHTNESS in kwargs:
                level = max(
                    1, round(brightness_to_value(LEVELS, kwargs[ATTR_BRIGHTNESS]))
                )
            elif state.level == 0:
                # Entering dimmer mode resets the level to 0, which would
                # otherwise turn the light "on" but dark.
                level = 100
        try:
            await self.coordinator.async_command(self.coordinator.client.turn_on(level))
        except MfiError as err:
            raise HomeAssistantError(str(err)) from err

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn off."""
        try:
            await self.coordinator.async_command(self.coordinator.client.turn_off())
        except MfiError as err:
            raise HomeAssistantError(str(err)) from err
