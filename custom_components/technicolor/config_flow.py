"""Config flow to configure the Technicolor integration."""
from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from technicolorgateway import TechnicolorGateway

from homeassistant import config_entries
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT, CONF_USERNAME
from homeassistant.data_entry_flow import FlowResult

from .const import DEFAULT_PORT, DOMAIN

_LOGGER = logging.getLogger(__name__)


def _test_connection(data: dict[str, Any]) -> None:
    gateway = TechnicolorGateway(
        data[CONF_HOST], str(data[CONF_PORT]), data[CONF_USERNAME], data[CONF_PASSWORD]
    )
    gateway.authenticate()
    gateway.logout()


class TechnicolorFlowHandler(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input = {CONF_PORT: DEFAULT_PORT, **user_input}
            await self.async_set_unique_id(user_input[CONF_HOST])
            self._abort_if_unique_id_configured()
            try:
                await self.hass.async_add_executor_job(_test_connection, user_input)
            except Exception:  # noqa: BLE001
                _LOGGER.debug("Connection test failed", exc_info=True)
                errors["base"] = "cannot_connect"
            else:
                return self.async_create_entry(title=user_input[CONF_HOST], data=user_input)

        user_input = user_input or {}
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_HOST, default=user_input.get(CONF_HOST, "192.168.1.1")): str,
                    vol.Required(CONF_PORT, default=user_input.get(CONF_PORT, DEFAULT_PORT)): int,
                    vol.Required(CONF_USERNAME, default=user_input.get(CONF_USERNAME, "")): str,
                    vol.Required(CONF_PASSWORD): str,
                }
            ),
            errors=errors,
        )
