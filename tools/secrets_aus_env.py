#!/usr/bin/env python3
"""Überträgt Device Tokens (und optional TB_HOST) aus .env nach firmware/bank/secrets.h.

Legt secrets.h aus der Vorlage an, falls sie fehlt. WLAN_SSID und WLAN_PASSWORT
werden nie verändert, die trägst du selbst ein.

  .venv/bin/python tools/secrets_aus_env.py            # Tokens übertragen
  .venv/bin/python tools/secrets_aus_env.py --host     # zusätzlich LAN-IP des Macs (en0) setzen
"""
import re
import shutil
import subprocess
import sys

from tblib import ROOT, load_env

SECRETS = ROOT / "firmware" / "bank" / "secrets.h"
VORLAGE = ROOT / "firmware" / "bank" / "secrets.h.example"


def setze(text: str, name: str, wert: str) -> str:
    return re.sub(rf'(#define {name}\s+)"[^"]*"', lambda m: f'{m.group(1)}"{wert}"', text)


def main() -> int:
    env = load_env()
    if not SECRETS.exists():
        shutil.copy(VORLAGE, SECRETS)
        print("secrets.h aus Vorlage angelegt")
    text = SECRETS.read_text(encoding="utf-8")
    for i in (1, 2, 3):
        tok = env.get(f"BANK{i}_TOKEN", "")
        if not tok:
            print(f"BANK{i}_TOKEN fehlt in .env (erst tools/tb_setup.py ausführen)")
            return 1
        text = setze(text, f"TOKEN_BANK{i}", tok)
    if "--host" in sys.argv:
        ip = subprocess.run(["ipconfig", "getifaddr", "en0"], capture_output=True,
                            text=True).stdout.strip()
        if ip:
            text = setze(text, "TB_HOST", ip)
            print("TB_HOST =", ip)
    SECRETS.write_text(text, encoding="utf-8")
    print("Tokens in", SECRETS.relative_to(ROOT), "eingetragen.",
          "WLAN_SSID/WLAN_PASSWORT bitte selbst prüfen.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
