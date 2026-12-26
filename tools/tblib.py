"""Kleine Hilfsbibliothek für die ThingsBoard REST API (nur requests)."""
from __future__ import annotations

import os
import pathlib
import time

import requests

ROOT = pathlib.Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env"


def load_env(path: pathlib.Path = ENV_FILE) -> dict:
    env = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip()
    # Umgebungsvariablen haben Vorrang
    for k in list(env):
        if k in os.environ:
            env[k] = os.environ[k]
    return env


def set_env_value(key: str, value: str, path: pathlib.Path = ENV_FILE) -> None:
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    out, found = [], False
    for line in lines:
        if line.startswith(key + "="):
            out.append(f"{key}={value}")
            found = True
        else:
            out.append(line)
    if not found:
        out.append(f"{key}={value}")
    path.write_text("\n".join(out) + "\n", encoding="utf-8")


class TB:
    def __init__(self, url: str):
        self.url = url.rstrip("/")
        self.s = requests.Session()

    def wait_ready(self, timeout: float = 180) -> None:
        end = time.time() + timeout
        while time.time() < end:
            try:
                if self.s.get(self.url + "/login", timeout=3).status_code == 200:
                    return
            except requests.RequestException:
                pass
            time.sleep(2)
        raise RuntimeError("ThingsBoard nicht erreichbar: " + self.url)

    def login(self, user: str, password: str) -> None:
        r = self.s.post(self.url + "/api/auth/login",
                        json={"username": user, "password": password}, timeout=10)
        r.raise_for_status()
        self.s.headers["X-Authorization"] = "Bearer " + r.json()["token"]

    def req(self, method: str, path: str, **kw):
        r = self.s.request(method, self.url + path, timeout=30, **kw)
        if r.status_code >= 400:
            raise RuntimeError(f"{method} {path} -> {r.status_code}: {r.text[:500]}")
        if r.text:
            try:
                return r.json()
            except ValueError:
                return r.text
        return None

    def get(self, path, **kw):
        return self.req("GET", path, **kw)

    def post(self, path, **kw):
        return self.req("POST", path, **kw)

    def delete(self, path, **kw):
        return self.req("DELETE", path, **kw)

    def find_in_page(self, path: str, name: str, key: str = "name"):
        data = self.get(path, params={"pageSize": 100, "page": 0, "textSearch": name})
        for e in data.get("data", []):
            if e.get(key) == name:
                return e
        return None

    # --- Geräte ---
    def device_by_name(self, name: str):
        try:
            return self.get("/api/tenant/devices", params={"deviceName": name})
        except RuntimeError:
            return None

    def save_attributes(self, entity_type: str, entity_id: str, scope: str, values: dict):
        return self.post(f"/api/plugins/telemetry/{entity_type}/{entity_id}/attributes/{scope}",
                         json=values)

    def get_attributes(self, entity_type: str, entity_id: str, scope: str, keys=None) -> dict:
        params = {"keys": ",".join(keys)} if keys else None
        data = self.get(f"/api/plugins/telemetry/{entity_type}/{entity_id}/values/attributes/{scope}",
                        params=params)
        return {d["key"]: d["value"] for d in data}

    def latest_ts(self, entity_type: str, entity_id: str, keys) -> dict:
        data = self.get(f"/api/plugins/telemetry/{entity_type}/{entity_id}/values/timeseries",
                        params={"keys": ",".join(keys)})
        return {k: v[0]["value"] for k, v in data.items() if v}

    def alarms(self, entity_type: str, entity_id: str, status: str = "ACTIVE_UNACK"):
        params = {"pageSize": 100, "page": 0, "sortProperty": "createdTime", "sortOrder": "DESC"}
        if status:
            params["searchStatus"] = status.split("_")[0] if status in ("ACTIVE", "CLEARED") else None
            params["status"] = status if status not in ("ACTIVE", "CLEARED") else None
        params = {k: v for k, v in params.items() if v is not None}
        return self.get(f"/api/alarm/{entity_type}/{entity_id}", params=params)["data"]
