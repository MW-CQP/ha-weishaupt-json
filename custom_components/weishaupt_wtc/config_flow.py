"""Einrichtung über die Oberfläche."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType

from .bus import async_scan
from .client import WeishauptAuthError, WeishauptClient, WeishauptError, WeishauptNameError
from .const import DOMAIN

SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST): str,
        vol.Required(CONF_USERNAME, default="admin"): str,
        vol.Required(CONF_PASSWORD): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        ),
    }
)


class WeishauptConfigFlow(ConfigFlow, domain=DOMAIN):
    """Prüft die Zugangsdaten mit einem Busscan."""

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._async_step("user", user_input)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self._async_step("reconfigure", user_input)

    async def _async_step(
        self, step_id: str, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        errors = {}
        if user_input is not None:
            if step_id == "user":
                self._async_abort_entries_match({CONF_HOST: user_input[CONF_HOST]})
            client = WeishauptClient(
                async_get_clientsession(self.hass),
                user_input[CONF_HOST],
                user_input[CONF_USERNAME],
                user_input[CONF_PASSWORD],
            )
            try:
                await async_scan(client)
            except WeishauptAuthError:
                errors["base"] = "invalid_auth"
            except WeishauptNameError:
                errors["base"] = "unknown_host"
            except WeishauptError:
                errors["base"] = "cannot_connect"
            else:
                if step_id == "reconfigure":
                    return self.async_update_reload_and_abort(
                        self._get_reconfigure_entry(), data=user_input
                    )
                return self.async_create_entry(
                    title=f"Weishaupt ({user_input[CONF_HOST]})", data=user_input
                )
        suggested = user_input
        if suggested is None and step_id == "reconfigure":
            suggested = dict(self._get_reconfigure_entry().data)
            del suggested[CONF_PASSWORD]
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(SCHEMA, suggested),
            errors=errors,
        )
