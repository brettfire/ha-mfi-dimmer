"""Config flow for the mFi in-wall dimmer."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    SOURCE_REAUTH,
    SOURCE_RECONFIGURE,
    ConfigFlow,
    ConfigFlowResult,
)
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT, CONF_USERNAME
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .client import MfiAuthError, MfiClient, MfiError, MfiUnsupportedError
from .const import CONF_HOST_KEY, DEFAULT_USERNAME, DOMAIN

_LOGGER = logging.getLogger(__name__)

SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST): str,
        vol.Required(CONF_USERNAME, default=DEFAULT_USERNAME): str,
        vol.Required(CONF_PASSWORD): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        ),
        vol.Required(CONF_PORT, default=22): vol.All(int, vol.Range(min=1, max=65535)),
    }
)


class MfiConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add a switch, or update its address or password."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the address and login, then check them on the switch."""
        errors: dict[str, str] = {}
        if user_input is not None:
            client = MfiClient(
                user_input[CONF_HOST],
                user_input[CONF_USERNAME],
                user_input[CONF_PASSWORD],
                port=user_input[CONF_PORT],
            )
            try:
                info = await client.info()
            except MfiAuthError:
                errors["base"] = "invalid_auth"
            except MfiUnsupportedError:
                errors["base"] = "unsupported"
            except MfiError:
                errors["base"] = "cannot_connect"
            except Exception:
                _LOGGER.exception("Unexpected error while adding the switch")
                errors["base"] = "unknown"
            else:
                await self.async_set_unique_id(info.mac)
                data = {**user_input, CONF_HOST_KEY: info.host_key}
                if self.source in (SOURCE_REAUTH, SOURCE_RECONFIGURE):
                    self._abort_if_unique_id_mismatch()
                    return self.async_update_reload_and_abort(
                        self._existing_entry(), data=data
                    )
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title="mFi Dimmer", data=data)
            finally:
                await client.close()

        suggested = user_input
        if suggested is None and self.source in (SOURCE_REAUTH, SOURCE_RECONFIGURE):
            suggested = self._existing_entry().data
        # Never send a stored or mistyped password back to the browser.
        suggested = {k: v for k, v in (suggested or {}).items() if k != CONF_PASSWORD}
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(SCHEMA, suggested),
            errors=errors,
        )

    def _existing_entry(self):
        if self.source == SOURCE_REAUTH:
            return self._get_reauth_entry()
        return self._get_reconfigure_entry()

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Ask again after the switch refused the login or changed identity."""
        return await self.async_step_user()

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the address or login."""
        return await self.async_step_user()
