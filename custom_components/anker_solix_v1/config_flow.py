"""Config flow: search the network, mDNS discovery, or enter the address by hand."""

from __future__ import annotations

import ipaddress
import logging
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import callback
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from . import protocol as P
from .client import V1Error, probe, scan
from .const import (
    CONF_KEEPALIVE,
    CONF_READ_ONLY,
    CONF_REGISTER_FC,
    CONF_SCAN_INTERVAL,
    CONF_UNIT_ID,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MIN_SCAN_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)
MAX_SCAN_HOSTS = 1024
CONF_NETWORK = "network"


def _title(ident: P.Identity) -> str:
    return f"Anker SOLIX V1 ({ident.serial[-6:] if ident.serial else ident.model})"


class V1ConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._found: list[tuple[str, P.Identity, str]] = []
        self._port = P.DEFAULT_PORT
        self._disc: dict[str, Any] = {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(step_id="user", menu_options=["search", "manual"])

    # --- enter address by hand
    async def async_step_manual(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            host, port = user_input[CONF_HOST].strip(), user_input[CONF_PORT]
            try:
                ident, fc = await probe(host, port, user_input.get(CONF_UNIT_ID, 1))
            except V1Error as err:
                _LOGGER.debug("probe %s:%s failed: %s", host, port, err)
                errors["base"] = "not_v1" if "not an Anker" in str(err) else "cannot_connect"
            else:
                return await self._create(host, port, user_input.get(CONF_UNIT_ID, 1), ident, fc,
                                          user_input.get(CONF_READ_ONLY, False))
        schema = vol.Schema({
            vol.Required(CONF_HOST, default=(user_input or {}).get(CONF_HOST, "")): str,
            vol.Required(CONF_PORT, default=(user_input or {}).get(CONF_PORT, P.DEFAULT_PORT)): int,
            vol.Required(CONF_UNIT_ID, default=1): vol.All(int, vol.Range(min=0, max=247)),
            vol.Required(CONF_READ_ONLY, default=False): bool,
        })
        return self.async_show_form(step_id="manual", data_schema=schema, errors=errors)

    # --- search the local network(s) of Home Assistant
    async def async_step_search(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        schema = vol.Schema({
            vol.Required(CONF_PORT, default=(user_input or {}).get(CONF_PORT, P.DEFAULT_PORT)): int,
            vol.Optional(CONF_NETWORK, default=(user_input or {}).get(CONF_NETWORK, "")): str,
        })
        if user_input is None:
            return self.async_show_form(step_id="search", data_schema=schema)
        self._port = user_input[CONF_PORT]
        if (cidr := (user_input.get(CONF_NETWORK) or "").strip()):
            try:
                net = ipaddress.ip_network(cidr, strict=False)
            except ValueError:
                return self.async_show_form(step_id="search", data_schema=schema, errors={CONF_NETWORK: "bad_network"})
            if net.num_addresses > MAX_SCAN_HOSTS + 2:
                return self.async_show_form(step_id="search", data_schema=schema, errors={CONF_NETWORK: "network_too_big"})
            hosts = [str(h) for h in net.hosts()]
        else:
            hosts = await self._local_hosts()
        found = await scan(hosts, self._port)
        known = {e.unique_id for e in self._async_current_entries()}
        self._found = [(h, i, fc) for h, i, fc in found if (i.serial or h) not in known]
        if not self._found:
            return self.async_show_form(step_id="search", errors={"base": "none_found"}, data_schema=schema)
        return await self.async_step_pick()

    async def async_step_pick(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        options = {h: f"{h} · {i.model} · {i.serial}" for h, i, _ in self._found}
        if user_input is not None:
            h, ident, fc = next(x for x in self._found if x[0] == user_input[CONF_HOST])
            return await self._create(h, self._port, 1, ident, fc, user_input.get(CONF_READ_ONLY, False))
        return self.async_show_form(step_id="pick", data_schema=vol.Schema({
            vol.Required(CONF_HOST): vol.In(options),
            vol.Required(CONF_READ_ONLY, default=False): bool,
        }))

    async def _local_hosts(self) -> list[str]:
        from homeassistant.components import network

        hosts: list[str] = []
        for adapter in await network.async_get_adapters(self.hass):
            if not adapter["enabled"]:
                continue
            for ip in adapter["ipv4"]:
                net = ipaddress.ip_network(f"{ip['address']}/{max(ip['network_prefix'], 22)}", strict=False)
                if net.is_loopback or net.is_link_local:
                    continue
                hosts += [str(h) for h in net.hosts() if str(h) != ip["address"]]
        return list(dict.fromkeys(hosts))[:MAX_SCAN_HOSTS]

    # --- mDNS (if the V1 announces _anker_power._udp like other Anker Modbus devices)
    async def async_step_zeroconf(self, discovery_info: ZeroconfServiceInfo) -> ConfigFlowResult:
        host = str(discovery_info.ip_address)
        # the V1 announces pn=A5191 sn=... (other Anker devices use the same service type)
        pn = str((discovery_info.properties or {}).get("pn", ""))
        if pn and not pn.upper().startswith(P.MODEL_PREFIX):
            return self.async_abort(reason="not_v1")
        try:
            ident, fc = await probe(host, P.DEFAULT_PORT)
        except V1Error:
            return self.async_abort(reason="not_v1")
        await self.async_set_unique_id(ident.serial or host)
        self._abort_if_unique_id_configured(updates={CONF_HOST: host})
        self._disc = {"host": host, "ident": ident, "fc": fc}
        self.context["title_placeholders"] = {"name": _title(ident)}
        return await self.async_step_confirm()

    async def async_step_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        d = self._disc
        if user_input is not None:
            return await self._create(d["host"], P.DEFAULT_PORT, 1, d["ident"], d["fc"], user_input.get(CONF_READ_ONLY, False))
        return self.async_show_form(step_id="confirm", data_schema=vol.Schema({vol.Required(CONF_READ_ONLY, default=False): bool}),
                                    description_placeholders={"host": d["host"], "model": d["ident"].model})

    async def _create(self, host: str, port: int, unit: int, ident: P.Identity, fc: str, read_only: bool) -> ConfigFlowResult:
        await self.async_set_unique_id(ident.serial or f"{host}:{port}")
        self._abort_if_unique_id_configured(updates={CONF_HOST: host, CONF_PORT: port})
        return self.async_create_entry(
            title=_title(ident),
            data={CONF_HOST: host, CONF_PORT: port, CONF_UNIT_ID: unit, CONF_REGISTER_FC: fc},
            options={CONF_READ_ONLY: read_only, CONF_SCAN_INTERVAL: DEFAULT_SCAN_INTERVAL, CONF_KEEPALIVE: True},
        )

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                ident, fc = await probe(user_input[CONF_HOST], user_input[CONF_PORT], entry.data.get(CONF_UNIT_ID, 1))
            except V1Error:
                errors["base"] = "cannot_connect"
            else:
                await self.async_set_unique_id(ident.serial or f"{user_input[CONF_HOST]}:{user_input[CONF_PORT]}")
                self._abort_if_unique_id_mismatch(reason="wrong_device")
                return self.async_update_reload_and_abort(entry, data_updates={
                    CONF_HOST: user_input[CONF_HOST], CONF_PORT: user_input[CONF_PORT], CONF_REGISTER_FC: fc})
        return self.async_show_form(step_id="reconfigure", errors=errors, data_schema=vol.Schema({
            vol.Required(CONF_HOST, default=entry.data[CONF_HOST]): str,
            vol.Required(CONF_PORT, default=entry.data[CONF_PORT]): int,
        }))

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return V1OptionsFlow()


class V1OptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        o = self.config_entry.options
        return self.async_show_form(step_id="init", data_schema=vol.Schema({
            vol.Required(CONF_READ_ONLY, default=o.get(CONF_READ_ONLY, False)): bool,
            vol.Required(CONF_SCAN_INTERVAL, default=o.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)):
                vol.All(int, vol.Range(min=MIN_SCAN_INTERVAL, max=300)),
            vol.Required(CONF_KEEPALIVE, default=o.get(CONF_KEEPALIVE, True)): bool,
        }))
