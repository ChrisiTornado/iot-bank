#!/usr/bin/env python3
"""Simulator für Bankfilialen, die gerade nicht als echtes Haus vorhanden sind.

Jede simulierte Filiale meldet sich wie die Firmware per MQTT bei ThingsBoard an
(gleicher Token, gleiche Topics, gleiche JSON-Felder) und nutzt über ctypes exakt die
Firmware-Logik (firmware/bank/src/core/BankCore.cpp).

Interaktiv:
    .venv/bin/python sim/simulator.py 1 2        # Filiale 1 und 2 simulieren
Befehle (Nummer = Filiale):
    1 gas an | 1 gas aus     Gas am Sensor
    1 bewegung               PIR meldet Bewegung
    2 knopf                  Überfallknopf
    1 karte [n]              RFID-Karte (ohne n: eigene Karte der Filiale)
    3 geld 80                Geldstand setzen (wie Serieller Befehl am Haus)
    1 ausfall | 1 an         Strom weg (keine Lebenszeichen) / wieder an
    1 neustart               Neustart mit gespeichertem Zustand
    status                   Zustand aller simulierten Filialen
    ende
"""
from __future__ import annotations

import json
import pathlib
import sys
import threading
import time

import paho.mqtt.client as mqtt

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "tools"))
from bankcore import Core  # noqa: E402
from tblib import load_env  # noqa: E402

LEBENSZEICHEN_S = 5.0
TAKT_S = 0.05
ANFRAGE = json.dumps({"sharedKeys": "b1,b2,b3,on1,on2,on3,alleHoechste,freigabe,geld"})


def _ms() -> int:
    return int(time.monotonic() * 1000)


class SimBank:
    def __init__(self, nr: int, env: dict | None = None, log=print, aufwaerm_ms: int = 0):
        self.nr = nr
        self.env = env or load_env()
        self.log = log
        self.aufwaerm_ms = aufwaerm_ms
        self.lock = threading.RLock()
        self.core = Core(nr, aufwaerm_ms=aufwaerm_ms)
        self.gas = False
        self._bewegung = self._knopf = False
        self._karte = 0
        self.aus = {}
        self.ereignisse: list[str] = []
        self.empfangen: list[dict] = []
        self.strom = False
        self._lauf = False
        self._thread = None
        self._client = None
        self._letzte_zeile = ""

    # ---------- Verbindung ----------
    def _neuer_client(self):
        c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"sim-bank{self.nr}")
        c.username_pw_set(self.env[f"BANK{self.nr}_TOKEN"])
        c.reconnect_delay_set(1, 5)
        c.on_connect = self._on_connect
        c.on_message = self._on_message
        c.on_disconnect = lambda *a: self.log(f"[sim F{self.nr}] MQTT getrennt")
        return c

    def _on_connect(self, c, userdata, flags, rc, props=None):
        if rc != 0:
            self.log(f"[sim F{self.nr}] MQTT abgelehnt: {rc}")
            return
        c.subscribe([("v1/devices/me/attributes", 1), ("v1/devices/me/attributes/response/+", 1)])
        c.publish("v1/devices/me/attributes/request/1", ANFRAGE, qos=1)
        self.log(f"[sim F{self.nr}] MQTT verbunden")
        self._senden()

    def _on_message(self, c, userdata, msg):
        try:
            d = json.loads(msg.payload)
        except ValueError:
            return
        if msg.topic.startswith("v1/devices/me/attributes/response/"):
            d = d.get("shared", {})
        with self.lock:
            self.empfangen.append(d)
            for n in (1, 2, 3):
                if isinstance(d.get(f"b{n}"), dict):
                    self.core.set_filiale(n, d[f"b{n}"])
                if isinstance(d.get(f"on{n}"), bool):
                    self.core.set_online(n, d[f"on{n}"])
            if isinstance(d.get("alleHoechste"), bool):
                self.core.set_alle_hoechste(d["alleHoechste"])
            if isinstance(d.get("freigabe"), bool):
                self.core.set_freigabe(d["freigabe"])
            if isinstance(d.get("geld"), (int, float)) and not isinstance(d.get("geld"), bool):
                self.core.set_geld(int(d["geld"]))

    def verbunden(self) -> bool:
        return bool(self._client and self._client.is_connected())

    def _senden(self, ereignis: str = ""):
        if not self.verbunden():
            return False
        with self.lock:
            d = self.core.eigene()
            a = self.aus or self.core.aus()
        d.update({"stufe": a["stufeNr"], "stufeText": a["stufe"], "tuerAuf": a["tuerAuf"],
                  "fensterAuf": a["fensterAuf"], "luefter": a["luefter"],
                  "gasJetzt": a["gasJetzt"], "allesVoll": a["allesVoll"], "quelle": "simulator"})
        if ereignis:
            d["ereignis"] = ereignis
        self._client.publish("v1/devices/me/telemetry", json.dumps(d), qos=1)
        return True

    # ---------- Lebenszyklus ----------
    def start(self):
        """Strom an: verbinden und Hauptschleife starten."""
        if self.strom:
            return self
        self.strom = True
        self._client = self._neuer_client()
        self._client.connect_async(self.env.get("TB_MQTT_HOST", "localhost"),
                                   int(self.env.get("TB_MQTT_PORT", 1883)), keepalive=10)
        self._client.loop_start()
        self._lauf = True
        self._thread = threading.Thread(target=self._schleife, daemon=True)
        self._thread.start()
        return self

    def ausfall(self):
        """Strom weg: keine Lebenszeichen mehr, Socket hart schließen (kein MQTT DISCONNECT)."""
        if not self.strom:
            return
        self.strom = False
        self._lauf = False
        if self._thread:
            self._thread.join()
        c = self._client
        self._client = None
        try:
            c.loop_stop()
            if c.socket():
                c.socket().close()
        except Exception:  # noqa: BLE001
            pass
        self.log(f"[sim F{self.nr}] AUSFALL (Strom weg)")

    def stop(self):
        if not self.strom:
            return
        self._lauf = False
        if self._thread:
            self._thread.join()
        self.strom = False
        c, self._client = self._client, None
        c.disconnect()
        c.loop_stop()

    def neustart(self):
        """Neustart des ESP32: Zustand aus dem 'NVS' (Persist) wiederherstellen."""
        with self.lock:
            p = self.core.sichern()
        self.ausfall()
        self.core = Core(self.nr, aufwaerm_ms=self.aufwaerm_ms)
        ok = self.core.laden(p)
        self.log(f"[sim F{self.nr}] Neustart, Zustand geladen: {ok}")
        self.start()

    def _schleife(self):
        letzte = 0.0
        while self._lauf:
            with self.lock:
                self.aus = self.core.schritt(_ms(), gas=self.gas, bewegung=self._bewegung,
                                             knopf=self._knopf, karte=self._karte,
                                             cloud=self.verbunden())
                self._bewegung = self._knopf = False
                self._karte = 0
                ev = self.core.ereignis()
                geaendert = self.core.geaendert()
            if ev:
                self.ereignisse.append(ev)
                self.log(f"[sim F{self.nr}] >>> {ev}")
            zeile = f"{self.aus['zeile1']} | {self.aus['zeile2']}"
            if zeile != self._letzte_zeile:
                self._letzte_zeile = zeile
                self.log(f"[sim F{self.nr}] LCD: {zeile}  (Ton {self.aus['ton']})")
            jetzt = time.monotonic()
            if geaendert or ev or jetzt - letzte >= LEBENSZEICHEN_S:
                if self._senden(ev):
                    letzte = jetzt
            time.sleep(TAKT_S)

    # ---------- Eingaben ----------
    def bewegung(self):
        with self.lock:
            self._bewegung = True

    def knopf(self):
        with self.lock:
            self._knopf = True

    def karte(self, filiale: int | None = None):
        with self.lock:
            self._karte = filiale if filiale is not None else self.nr

    def setze_gas(self, an: bool):
        self.gas = an

    def setze_geld(self, g: int):
        with self.lock:
            self.core.set_geld(g)

    def zustand(self) -> dict:
        with self.lock:
            return {"nr": self.nr, "strom": self.strom, "mqtt": self.verbunden(),
                    **self.core.eigene(), **self.aus}


def interaktiv(nrs: list[int]) -> None:
    env = load_env()
    banks = {n: SimBank(n, env).start() for n in nrs}
    print(__doc__.split("Befehle")[1] if "Befehle" in __doc__ else "")
    try:
        while True:
            try:
                zeile = input("sim> ").strip().lower()
            except EOFError:
                break
            if not zeile:
                continue
            if zeile in ("ende", "quit", "exit"):
                break
            if zeile == "status":
                for b in banks.values():
                    z = b.zustand()
                    print(f"F{z['nr']}: Strom={z['strom']} MQTT={z['mqtt']} Stufe={z.get('stufe')} "
                          f"Geld={z['geld']} Gas={z['gas']} Einbruch={z['einbruch']} "
                          f"Ueberfall={z['ueberfall']}/{z['ueberfallId']} "
                          f"Ack={z['ack1']},{z['ack2']},{z['ack3']} Tuer={'auf' if z.get('tuerAuf') else 'zu'} "
                          f"Fenster={'auf' if z.get('fensterAuf') else 'zu'} Ton={z.get('ton')} "
                          f"LCD='{z.get('zeile1')}' '{z.get('zeile2')}'")
                continue
            teile = zeile.split()
            try:
                b = banks[int(teile[0])]
            except (ValueError, KeyError):
                print("Erst die Filialnummer (eine der simulierten:", list(banks), ")")
                continue
            cmd, arg = (teile[1] if len(teile) > 1 else ""), teile[2:]
            if cmd == "gas":
                b.setze_gas(bool(arg) and arg[0] == "an")
            elif cmd == "bewegung":
                b.bewegung()
            elif cmd == "knopf":
                b.knopf()
            elif cmd == "karte":
                b.karte(int(arg[0]) if arg else None)
            elif cmd == "geld" and arg:
                b.setze_geld(int(arg[0]))
            elif cmd == "ausfall":
                b.ausfall()
            elif cmd == "an":
                b.start()
            elif cmd == "neustart":
                b.neustart()
            else:
                print("Unbekannter Befehl")
    finally:
        for b in banks.values():
            b.stop()


if __name__ == "__main__":
    nummern = [int(a) for a in sys.argv[1:]] or [1, 2]
    interaktiv(nummern)
