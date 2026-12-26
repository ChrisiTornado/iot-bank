#!/usr/bin/env python3
"""Legt den kompletten Bankverbund in ThingsBoard an (idempotent, beliebig oft ausführbar).

Tenant + Zentrale-Login, Rule Chain, Geräteprofil, Asset "Zentrale", Geräte bank1..3,
Attribute und Dashboard. Exportiert danach alles nach thingsboard/export/.

Aufruf:  .venv/bin/python tools/tb_setup.py
"""
from __future__ import annotations

import json
import os
import secrets
import sys
import time

from tblib import ROOT, TB, load_env, set_env_value
import rulechain
import dashboard

TENANT = "Bankverbund"
BANKS = ["bank1", "bank2", "bank3"]
START_GELD = {"bank1": 20, "bank2": 50, "bank3": 80}
EXPORT = ROOT / "thingsboard" / "export"


def ensure_tenant(tb: TB, env: dict) -> None:
    tb.login(env["TB_SYSADMIN_EMAIL"], env["TB_SYSADMIN_PASSWORD"])
    tenant = tb.find_in_page("/api/tenants", TENANT, key="title")
    if not tenant:
        tenant = tb.post("/api/tenant", json={"title": TENANT})
        print("Tenant angelegt:", TENANT)
    email = env["TB_ADMIN_EMAIL"]
    users = tb.get(f"/api/tenant/{tenant['id']['id']}/users",
                   params={"pageSize": 100, "page": 0, "textSearch": email})["data"]
    user = next((u for u in users if u["email"] == email), None)
    if not user:
        user = tb.post("/api/user", params={"sendActivationMail": "false"}, json={
            "email": email, "authority": "TENANT_ADMIN", "tenantId": tenant["id"],
            "firstName": "Zentrale", "lastName": "Bankverbund"})
        link = tb.get(f"/api/user/{user['id']['id']}/activationLink")
        token = link.split("activateToken=")[1]
        tb.post("/api/noauth/activate", params={"sendActivationMail": "false"},
                json={"activateToken": token, "password": env["TB_ADMIN_PASSWORD"]})
        print("Zentrale-Login angelegt:", email)


def ensure_rule_chain(tb: TB) -> dict:
    rc = tb.find_in_page("/api/ruleChains", rulechain.NAME)
    if not rc:
        rc = tb.post("/api/ruleChain", json={"name": rulechain.NAME, "type": "CORE",
                                             "debugMode": False})
        print("Rule Chain angelegt:", rulechain.NAME)
    comps = tb.get("/api/components", params={"componentTypes": "FILTER,ENRICHMENT,TRANSFORMATION,ACTION,FLOW",
                                              "ruleChainType": "CORE"})
    versions = {c["clazz"]: c.get("configurationVersion", 0) for c in comps}
    debug_until = int(time.time() * 1000) + 30 * 60 * 1000 if os.environ.get("TB_DEBUG") else 0
    meta = rulechain.metadata(rc["id"], versions, debug_until)
    tb.post("/api/ruleChain/metadata", json=meta)
    return rc


def ensure_device_profile(tb: TB, rc: dict) -> dict:
    prof = tb.find_in_page("/api/deviceProfiles", "Bank")
    body = prof or {
        "name": "Bank", "type": "DEFAULT", "transportType": "DEFAULT",
        "provisionType": "DISABLED",
        "profileData": {"configuration": {"type": "DEFAULT"},
                        "transportConfiguration": {"type": "DEFAULT"},
                        "provisionConfiguration": {"type": "DISABLED"}},
    }
    body["defaultRuleChainId"] = rc["id"]
    body["description"] = "KS5009 Bankfiliale (ESP32)"
    return tb.post("/api/deviceProfile", json=body)


def ensure_asset_profile(tb: TB, rc: dict) -> dict:
    prof = tb.find_in_page("/api/assetProfiles", "Zentrale")
    body = prof or {"name": "Zentrale"}
    body["defaultRuleChainId"] = rc["id"]
    return tb.post("/api/assetProfile", json=body)


def ensure_devices(tb: TB, env: dict, profile: dict) -> dict:
    devices = {}
    for i, name in enumerate(BANKS, start=1):
        key = f"BANK{i}_TOKEN"
        token = env.get(key) or secrets.token_urlsafe(15)
        if not env.get(key):
            set_env_value(key, token)
            env[key] = token
            print(f"{key} erzeugt und in .env eingetragen")
        dev = tb.device_by_name(name)
        if not dev:
            dev = tb.post("/api/device", params={"accessToken": token}, json={
                "name": name, "label": f"Filiale {i}", "deviceProfileId": profile["id"]})
            print("Gerät angelegt:", name)
        else:
            dev["deviceProfileId"] = profile["id"]
            dev = tb.post("/api/device", json=dev)
            cred = tb.get(f"/api/device/{dev['id']['id']}/credentials")
            if cred["credentialsId"] != token:
                cred["credentialsId"] = token
                tb.post("/api/device/credentials", json=cred)
        did = dev["id"]["id"]
        # Aufräumen: frühere Versionen haben diese Schlüssel versehentlich im SERVER_SCOPE abgelegt
        stale = [k for k in ("on1", "on2", "on3", "alleHoechste")
                 if k in tb.get_attributes("DEVICE", did, "SERVER_SCOPE")]
        if stale:
            tb.delete(f"/api/plugins/telemetry/DEVICE/{did}/SERVER_SCOPE", params={"keys": ",".join(stale)})
        # 15 s Lebenszeichen-Timeout je Gerät (Serverattribut, Millisekunden)
        tb.save_attributes("DEVICE", did, "SERVER_SCOPE", {"inactivityTimeout": 15000})
        shared = tb.get_attributes("DEVICE", did, "SHARED_SCOPE")
        init = {}
        if "geld" not in shared:
            init["geld"] = START_GELD[name]
        if "freigabe" not in shared:
            init["freigabe"] = False
        if "alleHoechste" not in shared:
            init["alleHoechste"] = False
        if init:
            tb.save_attributes("DEVICE", did, "SHARED_SCOPE", init)
        devices[name] = dev
    return devices


def ensure_zentrale(tb: TB, profile: dict) -> dict:
    asset = tb.find_in_page("/api/tenant/assets", "Zentrale")
    if not asset:
        asset = tb.post("/api/asset", json={"name": "Zentrale", "assetProfileId": profile["id"]})
        print("Asset angelegt: Zentrale")
    attrs = tb.get_attributes("ASSET", asset["id"]["id"], "SERVER_SCOPE")
    if "alleHoechste" not in attrs:
        tb.save_attributes("ASSET", asset["id"]["id"], "SERVER_SCOPE", {"alleHoechste": False})
    return asset


def export_all(tb: TB, rc: dict, dprof: dict, dash: dict) -> None:
    EXPORT.mkdir(parents=True, exist_ok=True)

    def dump(name, data):
        (EXPORT / name).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n",
                                   encoding="utf-8")

    dump("rulechain_bankverbund.json", {
        "ruleChain": tb.get(f"/api/ruleChain/{rc['id']['id']}"),
        "metadata": tb.get(f"/api/ruleChain/{rc['id']['id']}/metadata")})
    dump("deviceprofile_bank.json", tb.get(f"/api/deviceProfile/{dprof['id']['id']}"))
    dump("dashboard_bankverbund.json", tb.get(f"/api/dashboard/{dash['id']['id']}"))
    print("Export nach", EXPORT.relative_to(ROOT))


def main() -> int:
    env = load_env()
    if not env.get("TB_ADMIN_PASSWORD"):
        print("Bitte TB_ADMIN_PASSWORD in .env eintragen (Vorlage: .env.example).")
        return 1
    tb = TB(env["TB_URL"])
    tb.wait_ready()
    ensure_tenant(tb, env)
    tb.login(env["TB_ADMIN_EMAIL"], env["TB_ADMIN_PASSWORD"])
    rc = ensure_rule_chain(tb)
    dprof = ensure_device_profile(tb, rc)
    aprof = ensure_asset_profile(tb, rc)
    devices = ensure_devices(tb, env, dprof)
    zentrale = ensure_zentrale(tb, aprof)
    dash = dashboard.ensure(tb, devices, zentrale)
    export_all(tb, rc, dprof, dash)
    print("\nFertig. Dashboard:", f"{env['TB_URL']}/dashboards/{dash['id']['id']}")
    print("Login:", env["TB_ADMIN_EMAIL"], "(Passwort aus .env)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
