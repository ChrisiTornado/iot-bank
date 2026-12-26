#!/usr/bin/env python3
"""Seriellen Monitor mitlesen und optional Befehle senden.

  .venv/bin/python tools/seriell.py [--port P] [--sekunden 30] [--befehl "status"] [--befehl ...]
Befehle werden nach 3 s im Abstand von 1 s gesendet.
"""
import argparse
import glob
import sys
import time

import serial

ap = argparse.ArgumentParser()
ap.add_argument("--port", default=(sorted(glob.glob("/dev/cu.usbserial-*")) or [""])[0])
ap.add_argument("--sekunden", type=float, default=30)
ap.add_argument("--befehl", action="append", default=[])
a = ap.parse_args()
s = serial.Serial(a.port, 115200, timeout=0.2)
start = time.time()
offen = list(a.befehl)
naechster = start + 3
while time.time() - start < a.sekunden:
    z = s.readline()
    if z:
        print(f"{time.time() - start:6.1f}s  {z.decode(errors='replace').rstrip()}", flush=True)
    if offen and time.time() >= naechster:
        b = offen.pop(0)
        print(f"{time.time() - start:6.1f}s  >>> {b}", flush=True)
        s.write((b + "\n").encode())
        naechster = time.time() + 1
s.close()
