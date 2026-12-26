"""Polling coordinator for the mFi in-wall dimmer."""

from __future__ import annotations

import logging
from collections.abc import Awaitable
from datetime import datetime

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.device_registry import (
    CONNECTION_NETWORK_MAC,
    DeviceInfo,
    format_mac,
)
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .client import MfiAuthError, MfiClient, MfiError, MfiInfo, MfiState
from .const import (
    CONFIRM_ATTEMPTS,
    CONFIRM_DELAY_SECONDS,
    DOMAIN,
    RETRY_AFTER_SECONDS,
    SCAN_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)

type MfiConfigEntry = ConfigEntry[MfiCoordinator]


class MfiCoordinator(DataUpdateCoordinator[MfiState]):
    """Keep the light's state current."""

    config_entry: MfiConfigEntry
    info: MfiInfo

    def __init__(
        self, hass: HomeAssistant, entry: MfiConfigEntry, client: MfiClient
    ) -> None:
        """Initialize."""
        super().__init__(
            hass,
            _LOGGER,
            name=entry.title,
            config_entry=entry,
            update_interval=SCAN_INTERVAL,
            always_update=False,
        )
        self.client = client
        self._cancel_confirm: CALLBACK_TYPE | None = None

    async def _async_setup(self) -> None:
        try:
            self.info = await self.client.info()
        except MfiAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except MfiError as err:
            raise UpdateFailed(str(err)) from err

    async def _async_update_data(self) -> MfiState:
        try:
            return await self.client.read()
        except MfiAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except MfiError as err:
            raise UpdateFailed(str(err), retry_after=RETRY_AFTER_SECONDS) from err

    async def async_command(self, command: Awaitable[MfiState]) -> None:
        """Run a command, show its result, and check shortly after that it stuck."""
        self.async_cancel_confirm()
        self.async_set_updated_data(await command)
        self._schedule_confirm(CONFIRM_ATTEMPTS)

    @callback
    def async_cancel_confirm(self) -> None:
        """Forget a check that has not started yet."""
        if self._cancel_confirm:
            self._cancel_confirm()
            self._cancel_confirm = None

    @callback
    def _schedule_confirm(self, attempts: int) -> None:
        @callback
        def start(_now: datetime) -> None:
            self._cancel_confirm = None
            self.config_entry.async_create_background_task(
                self.hass, self._confirm(attempts), f"{DOMAIN} confirm"
            )

        self.async_cancel_confirm()
        self._cancel_confirm = async_call_later(self.hass, CONFIRM_DELAY_SECONDS, start)

    async def _confirm(self, attempts: int) -> None:
        try:
            state, repeated = await self.client.confirm()
        except MfiError as err:
            _LOGGER.debug("Could not confirm the last command: %s", err)
            return
        if repeated:
            _LOGGER.debug("The switch undid the last command; repeated it")
            self.async_set_updated_data(state)
            # A newer command brings its own check.
            if attempts > 1 and self._cancel_confirm is None:
                self._schedule_confirm(attempts - 1)

    @property
    def device_info(self) -> DeviceInfo:
        """Describe the switch to the device registry."""
        return DeviceInfo(
            identifiers={(DOMAIN, self.info.mac)},
            connections={(CONNECTION_NETWORK_MAC, format_mac(self.info.mac))},
            manufacturer="Ubiquiti",
            model="mFi In-Wall Dimmer",
            model_id="mFi-LD",
            name=self.config_entry.title,
            sw_version=self.info.firmware,
        )
