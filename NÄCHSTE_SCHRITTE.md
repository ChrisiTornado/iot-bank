# Nächste Schritte

> Wird laufend mitgeführt. Stand: Phase 1.

## Fertig und wie getestet
- arduino-cli 1.6.1 (Homebrew) installiert. Docker 29.8 / Compose v5.5 und Python 3.14 waren vorhanden.
- `firmware/gasalarm_original/`: Originalsketch mit `sketch.yaml` (ESP32 Core 3.1.3, Adafruit NeoPixel 1.16.0, LiquidCrystal I2C 1.1.2).
  - **Kompiliert** (`arduino-cli compile --profile ks5009 .`, 343 240 Bytes Flash). **Nicht geflasht.**

## Offen
- Phasen 2 bis 6 (ThingsBoard, Firmware, Simulator, Tests, Doku).
