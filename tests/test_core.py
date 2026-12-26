"""Unit-Tests der Firmware-Logik (BankCore, nativ gebaut, über ctypes).

Ein kleiner In-Memory-Verbund ersetzt ThingsBoard: nach jedem Schritt werden die
Zustände wie über die Shared Attributes bN an alle verteilt.
"""
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "sim"))
from bankcore import Core  # noqa: E402


class Verbund:
    def __init__(self, geld=(20, 50, 80), aufwaerm_ms=0):
        self.t = 1000
        self.c = {n: Core(n, aufwaerm_ms=aufwaerm_ms) for n in (1, 2, 3)}
        self.online = {1: True, 2: True, 3: True}
        self.cloud = {1: True, 2: True, 3: True}
        for n, g in zip((1, 2, 3), geld):
            self.c[n].set_geld(g)
        self.out = {}
        self.schritt()

    def verteilen(self):
        for n, core in self.c.items():
            if not self.cloud[n]:
                continue
            for m, other in self.c.items():
                if self.online[m] and self.cloud[m]:
                    core.set_filiale(m, other.eigene())
                core.set_online(m, self.online[m] and self.cloud[m])

    def schritt(self, ms=50, ein=None):
        ein = ein or {}
        """ein: {nr: {gas: True, ...}} für genau diesen Schritt."""
        self.t += ms
        for n, core in self.c.items():
            kw = ein.get(n, {})
            self.out[n] = core.schritt(self.t, cloud=self.cloud[n], **kw)
        self.verteilen()
        for n, core in self.c.items():
            self.out[n] = core.schritt(self.t, cloud=self.cloud[n])  # ohne Ereignisse
        return self.out

    def warten(self, ms, dauer=None):
        """ms lang Schritte machen, dauer: Eingaben, die die ganze Zeit anliegen."""
        ende = self.t + ms
        while self.t < ende:
            self.schritt(100, ein=dauer)
        return self.out


# ---------------- Sicherheitsstufen ----------------

@pytest.mark.parametrize("geld,stufe,tuer,fenster", [
    (0, "NIEDRIG", True, True), (29, "NIEDRIG", True, True),
    (30, "MITTEL", True, False), (70, "MITTEL", True, False),
    (71, "HOECHSTE", False, False), (100, "HOECHSTE", False, False)])
def test_stufe_nach_geld(geld, stufe, tuer, fenster):
    v = Verbund(geld=(geld, 10, 10))
    o = v.out[1]
    assert (o["stufe"], o["tuerAuf"], o["fensterAuf"]) == (stufe, tuer, fenster)
    assert o["pirScharf"] == (stufe == "HOECHSTE")


def test_alle_voll_hoechste_und_kann_nicht_abgeben():
    v = Verbund(geld=(90, 95, 80))
    for n in (1, 2, 3):
        assert v.out[n]["stufe"] == "HOECHSTE"
        assert v.out[n]["allesVoll"] is True
        assert v.out[n]["fensterAuf"] is False
    v.c[2].set_geld(60)
    v.schritt()
    assert v.out[1]["allesVoll"] is False


def test_dashboard_alle_hoechste():
    v = Verbund(geld=(10, 10, 10))
    assert v.out[1]["stufe"] == "NIEDRIG"
    for c in v.c.values():
        c.set_alle_hoechste(True)
    v.schritt()
    assert all(v.out[n]["stufe"] == "HOECHSTE" for n in (1, 2, 3))
    for c in v.c.values():
        c.set_alle_hoechste(False)
    v.schritt()
    assert v.out[1]["stufe"] == "NIEDRIG"


def test_ausfall_einer_filiale_alle_hoechste():
    v = Verbund(geld=(10, 10, 10))
    v.online[3] = False
    v.schritt()
    assert v.out[1]["stufe"] == "HOECHSTE" and v.out[2]["stufe"] == "HOECHSTE"


def test_eigener_verbindungsverlust_hoechste_ohne_cloud():
    v = Verbund(geld=(10, 10, 10))
    v.cloud[1] = False
    v.schritt()
    assert v.out[1]["stufe"] == "HOECHSTE"
    assert "OFFLN" in v.out[1]["zeile2"]


def test_unbekannte_filiale_gilt_als_offline():
    c = Core(1, aufwaerm_ms=0)
    c.set_geld(10)
    assert c.schritt(100)["stufe"] == "HOECHSTE"


# ---------------- Gas ----------------

def test_gas_oeffnet_trotz_hoechster_stufe_und_ohne_internet():
    v = Verbund(geld=(10, 10, 90))
    v.cloud[3] = False
    v.schritt()
    assert v.out[3]["stufe"] == "HOECHSTE" and v.out[3]["tuerAuf"] is False
    o = v.schritt(ein={3: {"gas": True}})[3]
    assert o["tuerAuf"] and o["fensterAuf"] and o["luefter"]
    assert o["ton"] == "gas" and o["licht"] == "gas"
    assert o["zeile1"] == "!! GASALARM !!"


def test_gas_bleibt_offen_bei_gleichzeitigem_einbruch():
    v = Verbund(geld=(10, 10, 90))
    v.schritt(ein={3: {"gas": True}})
    v.schritt(ein={3: {"bewegung": True}})
    assert v.c[3].eigene()["einbruch"] is True
    o = v.out[3]
    assert o["tuerAuf"] and o["fensterAuf"]


def test_gas_ende_nur_mit_eigener_karte_nach_10s_gasfrei():
    v = Verbund(geld=(10, 10, 10))
    v.schritt(ein={3: {"gas": True}})
    v.warten(3000)
    v.schritt(ein={3: {"karte": 3}})
    assert v.c[3].eigene()["gas"] is True          # zu früh
    v.warten(8000)
    assert v.c[3].eigene()["gas"] is True          # keine automatische Entwarnung
    v.schritt(ein={3: {"karte": 1}})
    assert v.c[3].eigene()["gas"] is True          # fremde Karte zählt nicht
    v.schritt(ein={3: {"karte": 3}})
    assert v.c[3].eigene()["gas"] is False
    assert v.out[3]["ton"] == "aus" and v.out[3]["luefter"] is False


def test_gas_karte_wirkt_nicht_solange_gas_messbar():
    v = Verbund()
    v.warten(15000, dauer={3: {"gas": True}})
    v.schritt(ein={3: {"gas": True, "karte": 3}})
    assert v.c[3].eigene()["gas"] is True


def test_gas_aufwaermzeit_sensor_ignoriert_demo_nicht():
    c = Core(3, aufwaerm_ms=20000)
    c.set_geld(10)
    assert c.schritt(1000, gas=True)["gasJetzt"] is False
    assert c.schritt(2000, demo=True)["gasJetzt"] is True
    c2 = Core(3, aufwaerm_ms=20000)
    c2.schritt(1000)
    assert c2.schritt(21500, gas=True)["gasJetzt"] is True


def test_gas_warnt_andere_filialen():
    v = Verbund(geld=(10, 10, 10))
    v.schritt(ein={3: {"gas": True}})
    o = v.out[1]
    assert o["ton"] == "piep" and o["zeile1"] == "WARNUNG F3" and o["zeile2"] == "Gasangriff"
    v.warten(500)
    assert v.out[1]["ton"] == "aus"                # nur ein kurzer Piepser
    assert v.out[1]["zeile1"] == "WARNUNG F3"      # Text bleibt
    assert v.out[1]["tuerAuf"] is True             # andere öffnen nicht


# ---------------- Einbruch ----------------

def test_bewegung_nur_bei_hoechster_stufe_scharf():
    v = Verbund(geld=(50, 10, 10))
    v.schritt(ein={1: {"bewegung": True}})
    assert v.c[1].eigene()["einbruch"] is False
    v.c[1].set_geld(80)
    v.schritt()
    v.schritt(ein={1: {"bewegung": True}})
    o = v.out[1]
    assert v.c[1].eigene()["einbruch"] is True
    assert o["ton"] == "einbruch" and not o["tuerAuf"] and not o["fensterAuf"]
    assert v.out[2]["zeile1"] == "WARNUNG F1" and v.out[2]["zeile2"] == "Einbruch"


def test_einbruch_ende_nur_mit_eigener_karte():
    v = Verbund(geld=(80, 10, 10))
    v.schritt(ein={1: {"bewegung": True}})
    v.warten(60000)
    assert v.c[1].eigene()["einbruch"] is True     # keine automatische Entwarnung
    v.schritt(ein={1: {"karte": 2}})
    assert v.c[1].eigene()["einbruch"] is True
    v.schritt(ein={1: {"karte": 3}})
    assert v.c[1].eigene()["einbruch"] is True
    v.schritt(ein={1: {"karte": 1}})
    assert v.c[1].eigene()["einbruch"] is False
    v.schritt(ein={1: {"bewegung": True}})           # Sperrzeit nach Quittieren
    assert v.c[1].eigene()["einbruch"] is False


def test_einbruch_bei_dashboard_hoechste():
    v = Verbund(geld=(10, 10, 10))
    for c in v.c.values():
        c.set_alle_hoechste(True)
    v.schritt()
    v.schritt(ein={1: {"bewegung": True}})
    assert v.c[1].eigene()["einbruch"] is True


# ---------------- Überfall ----------------

def test_ueberfall_still_in_eigener_filiale_alarm_bei_anderen():
    v = Verbund(geld=(10, 10, 10))
    vorher = dict(v.out[2])
    v.schritt(ein={2: {"knopf": True}})
    o2 = v.out[2]
    assert v.c[2].eigene()["ueberfall"] is True
    assert o2["ton"] == "aus" and o2["licht"] == "normal"
    assert (o2["zeile1"], o2["tuerAuf"], o2["fensterAuf"]) == \
           (vorher["zeile1"], vorher["tuerAuf"], vorher["fensterAuf"])
    for n in (1, 3):
        assert v.out[n]["ton"] == "ueberfall" and v.out[n]["zeile1"] == "UEBERFALL F2"


def test_ueberfall_braucht_zwei_verschiedene_bestaetigungen():
    v = Verbund(geld=(10, 10, 10))
    v.schritt(ein={2: {"knopf": True}})
    v.schritt(ein={1: {"karte": 1}})
    assert v.c[2].eigene()["ueberfall"] is True
    assert v.out[1]["ton"] == "aus" and v.out[1]["zeile2"] == "Quittiert"
    v.schritt(ein={1: {"karte": 1}})                 # dieselbe Filiale zweimal reicht nicht
    assert v.c[2].eigene()["ueberfall"] is True
    v.schritt(ein={2: {"karte": 2}})                 # eigene Karte der überfallenen Filiale zählt nicht
    assert v.c[2].eigene()["ueberfall"] is True
    v.schritt(ein={3: {"karte": 3}})
    v.schritt()
    assert v.c[2].eigene()["ueberfall"] is False
    assert v.out[1]["ton"] == "aus" and v.out[3]["ton"] == "aus"


def test_ueberfall_mit_ausfall_braucht_zentrale_freigabe():
    v = Verbund(geld=(10, 10, 10))
    v.schritt(ein={2: {"knopf": True}})
    v.online[3] = False
    v.schritt(ein={1: {"karte": 1}})
    v.schritt()
    assert v.c[2].eigene()["ueberfall"] is True    # Filiale 3 fehlt
    v.c[2].set_freigabe(True)
    v.schritt()
    assert v.c[2].eigene()["ueberfall"] is False


def test_zentrale_freigabe_ersetzt_keine_erreichbare_filiale():
    v = Verbund(geld=(10, 10, 10))
    v.schritt(ein={2: {"knopf": True}})
    v.c[2].set_freigabe(True)
    v.schritt(ein={1: {"karte": 1}})
    v.schritt()
    assert v.c[2].eigene()["ueberfall"] is True    # 3 ist online, muss selbst bestätigen


def test_ueberfall_bleibt_bei_cloudausfall():
    v = Verbund(geld=(10, 10, 10))
    v.schritt(ein={2: {"knopf": True}})
    for n in (1, 2, 3):
        v.cloud[n] = False
    v.schritt(ein={1: {"karte": 1}})
    v.schritt(ein={3: {"karte": 3}})
    v.warten(5000)
    assert v.c[2].eigene()["ueberfall"] is True
    assert all(v.out[n]["stufe"] == "HOECHSTE" for n in (1, 2, 3))
    for n in (1, 2, 3):
        v.cloud[n] = True
    v.schritt()
    v.schritt()
    assert v.c[2].eigene()["ueberfall"] is False   # Quittungen kommen nach Wiederverbindung an


def test_neuer_ueberfall_bekommt_neue_id():
    v = Verbund(geld=(10, 10, 10))
    v.schritt(ein={2: {"knopf": True}})
    id1 = v.c[2].eigene()["ueberfallId"]
    v.schritt(ein={1: {"karte": 1}})
    v.schritt(ein={3: {"karte": 3}})
    v.schritt()
    v.schritt(ein={2: {"knopf": True}})
    assert v.c[2].eigene()["ueberfallId"] > id1
    assert v.out[1]["ton"] == "ueberfall"          # alte Quittung gilt nicht


def test_ueberfall_id_nach_speicherverlust_groesser_als_alte_quittungen():
    v = Verbund(geld=(10, 10, 10))
    for _ in range(3):
        v.schritt(ein={2: {"knopf": True}})
        v.schritt(ein={1: {"karte": 1}})
        v.schritt(ein={3: {"karte": 3}})
        v.schritt()
    alt = v.c[2].eigene()["ueberfallId"]
    v.c[2] = Core(2, aufwaerm_ms=0)                # NVS gelöscht
    v.c[2].set_geld(10)
    v.schritt()
    v.schritt(ein={2: {"knopf": True}})
    assert v.c[2].eigene()["ueberfallId"] > alt
    assert v.c[2].eigene()["ueberfall"] is True


# ---------------- Neustart ----------------

def test_alarmzustand_uebersteht_neustart():
    v = Verbund(geld=(80, 10, 10))
    v.schritt(ein={1: {"bewegung": True}})
    v.schritt(ein={2: {"knopf": True}})
    v.schritt(ein={3: {"gas": True}})
    for n in (1, 2, 3):
        p = v.c[n].sichern()
        neu = Core(n, aufwaerm_ms=0)
        assert neu.laden(p)
        v.c[n] = neu
    v.schritt()
    assert v.c[1].eigene()["einbruch"] and v.c[2].eigene()["ueberfall"] and v.c[3].eigene()["gas"]
    assert v.out[3]["tuerAuf"] and v.out[1]["ton"] == "einbruch"


def test_neustart_ohne_cloud_kennt_ueberfall_der_anderen():
    v = Verbund(geld=(10, 10, 10))
    v.schritt(ein={2: {"knopf": True}})
    p = v.c[1].sichern()
    neu = Core(1, aufwaerm_ms=0)
    neu.laden(p)
    o = neu.schritt(10, cloud=False)
    assert o["ton"] == "ueberfall" and o["stufe"] == "HOECHSTE"


# ---------------- Töne-Zuordnung ----------------

def test_tonprioritaet_gas_vor_einbruch_vor_ueberfall():
    v = Verbund(geld=(80, 10, 10))
    v.schritt(ein={2: {"knopf": True}})
    assert v.out[1]["ton"] == "ueberfall"
    v.schritt(ein={1: {"bewegung": True}})
    assert v.out[1]["ton"] == "einbruch"
    v.schritt(ein={1: {"gas": True}})
    assert v.out[1]["ton"] == "gas"
