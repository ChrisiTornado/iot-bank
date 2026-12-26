"""Python-Anbindung (ctypes) an die Firmware-Logik BankCore.

Die Bibliothek wird aus firmware/bank/src/core/BankCore.cpp gebaut (make -C native).
Damit verhält sich jede simulierte Filiale exakt wie die Firmware auf dem ESP32.
"""
from __future__ import annotations

import ctypes as C
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parent.parent
LIB = ROOT / "native" / "build" / "libbankcore.dylib"

N = 3
STUFEN = {0: "NIEDRIG", 1: "MITTEL", 2: "HOECHSTE"}
TOENE = {0: "aus", 1: "gas", 2: "einbruch", 3: "ueberfall", 4: "piep"}
LICHT = {0: "normal", 1: "gas", 2: "einbruch", 3: "ueberfall", 4: "warnung"}


class Filiale(C.Structure):
    _fields_ = [("bekannt", C.c_bool), ("online", C.c_bool), ("geld", C.c_uint8),
                ("gas", C.c_bool), ("einbruch", C.c_bool), ("ueberfall", C.c_bool),
                ("ueberfallId", C.c_uint32), ("ack", C.c_uint32 * (N + 1))]

    def als_dict(self) -> dict:
        return {"geld": self.geld, "gas": self.gas, "einbruch": self.einbruch,
                "ueberfall": self.ueberfall, "ueberfallId": self.ueberfallId,
                "ack1": self.ack[1], "ack2": self.ack[2], "ack3": self.ack[3]}

    @classmethod
    def aus_dict(cls, d: dict) -> "Filiale":
        f = cls()
        f.bekannt = True
        f.geld = int(d.get("geld", 0))
        f.gas = bool(d.get("gas", False))
        f.einbruch = bool(d.get("einbruch", False))
        f.ueberfall = bool(d.get("ueberfall", False))
        f.ueberfallId = int(d.get("ueberfallId", 0))
        for j in range(1, N + 1):
            f.ack[j] = int(d.get(f"ack{j}", 0))
        return f


class Eingaben(C.Structure):
    _fields_ = [("jetztMs", C.c_uint32), ("gasSensor", C.c_bool), ("gasDemo", C.c_bool),
                ("bewegung", C.c_bool), ("knopf", C.c_bool), ("karte", C.c_int8),
                ("cloud", C.c_bool)]


class Ausgaben(C.Structure):
    _fields_ = [("stufe", C.c_uint8), ("allesVoll", C.c_bool), ("tuerAuf", C.c_bool),
                ("fensterAuf", C.c_bool), ("luefter", C.c_bool), ("pirScharf", C.c_bool),
                ("gasJetzt", C.c_bool), ("ton", C.c_uint8), ("licht", C.c_uint8),
                ("zeile1", C.c_char * 17), ("zeile2", C.c_char * 17)]


class Persist(C.Structure):
    _fields_ = [("magic", C.c_uint32), ("geld", C.c_uint8), ("gas", C.c_bool),
                ("einbruch", C.c_bool), ("ueberfall", C.c_bool), ("ueberfallId", C.c_uint32),
                ("naechsteId", C.c_uint32), ("ack", C.c_uint32 * (N + 1)),
                ("andere", Filiale * (N + 1))]


def _lade() -> C.CDLL:
    if not LIB.exists():
        subprocess.run(["make", "-C", str(ROOT / "native")], check=True)
    lib = C.CDLL(str(LIB))
    P = C.c_void_p
    sig = {
        "bc_neu": ([C.c_uint8], P),
        "bc_neu_konfig": ([C.c_uint8, C.c_uint32, C.c_uint32, C.c_uint32], P),
        "bc_frei": ([P], None),
        "bc_set_filiale": ([P, C.c_uint8, C.POINTER(Filiale)], None),
        "bc_set_online": ([P, C.c_uint8, C.c_bool], None),
        "bc_set_alle_hoechste": ([P, C.c_bool], None),
        "bc_set_freigabe": ([P, C.c_bool], None),
        "bc_set_geld": ([P, C.c_uint8], None),
        "bc_schritt": ([P, C.POINTER(Eingaben)], None),
        "bc_ausgaben": ([P, C.POINTER(Ausgaben)], None),
        "bc_eigene": ([P, C.POINTER(Filiale)], None),
        "bc_geaendert": ([P], C.c_bool),
        "bc_ereignis": ([P], C.c_char_p),
        "bc_sichern": ([P, C.POINTER(Persist)], None),
        "bc_laden": ([P, C.POINTER(Persist)], C.c_bool),
        "bc_groessen": ([C.c_int], C.c_size_t),
    }
    for name, (args, res) in sig.items():
        fn = getattr(lib, name)
        fn.argtypes = args
        fn.restype = res
    for i, s in enumerate((Filiale, Eingaben, Ausgaben, Persist)):
        if lib.bc_groessen(i) != C.sizeof(s):
            raise RuntimeError(f"Struct {s.__name__} passt nicht zu C++ "
                               f"({C.sizeof(s)} != {lib.bc_groessen(i)})")
    return lib


_lib = _lade()


class Core:
    """Eine Filiale mit der Firmware-Logik."""

    def __init__(self, nr: int, aufwaerm_ms: int | None = None, gas_frei_ms: int = 10000,
                 pir_sperre_ms: int = 30000):
        self.nr = nr
        if aufwaerm_ms is None:
            self._h = _lib.bc_neu(nr)
        else:
            self._h = _lib.bc_neu_konfig(nr, aufwaerm_ms, gas_frei_ms, pir_sperre_ms)

    def __del__(self):
        if getattr(self, "_h", None):
            _lib.bc_frei(self._h)
            self._h = None

    def set_filiale(self, n: int, d: dict):
        f = Filiale.aus_dict(d)
        _lib.bc_set_filiale(self._h, n, C.byref(f))

    def set_online(self, n: int, on: bool):
        _lib.bc_set_online(self._h, n, on)

    def set_alle_hoechste(self, on: bool):
        _lib.bc_set_alle_hoechste(self._h, on)

    def set_freigabe(self, on: bool):
        _lib.bc_set_freigabe(self._h, on)

    def set_geld(self, g: int):
        _lib.bc_set_geld(self._h, max(0, min(100, int(g))))

    def schritt(self, jetzt_ms: int, gas=False, demo=False, bewegung=False, knopf=False,
                karte=0, cloud=True) -> dict:
        e = Eingaben(jetzt_ms & 0xFFFFFFFF, gas, demo, bewegung, knopf, karte, cloud)
        _lib.bc_schritt(self._h, C.byref(e))
        return self.aus()

    def aus(self) -> dict:
        a = Ausgaben()
        _lib.bc_ausgaben(self._h, C.byref(a))
        return {"stufe": STUFEN[a.stufe], "allesVoll": a.allesVoll, "tuerAuf": a.tuerAuf,
                "fensterAuf": a.fensterAuf, "luefter": a.luefter, "pirScharf": a.pirScharf,
                "gasJetzt": a.gasJetzt, "ton": TOENE[a.ton], "licht": LICHT[a.licht],
                "zeile1": a.zeile1.decode(), "zeile2": a.zeile2.decode(), "stufeNr": a.stufe}

    def eigene(self) -> dict:
        f = Filiale()
        _lib.bc_eigene(self._h, C.byref(f))
        return f.als_dict()

    def geaendert(self) -> bool:
        return bool(_lib.bc_geaendert(self._h))

    def ereignis(self) -> str:
        return (_lib.bc_ereignis(self._h) or b"").decode()

    def sichern(self) -> Persist:
        p = Persist()
        _lib.bc_sichern(self._h, C.byref(p))
        return p

    def laden(self, p: Persist) -> bool:
        return bool(_lib.bc_laden(self._h, C.byref(p)))
