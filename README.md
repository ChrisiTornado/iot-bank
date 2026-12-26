# Vernetzte Bankfilialen (ESP32 KS5009 + ThingsBoard)

Drei Keyestudio-Smart-Home-Häuser (KS5009) simulieren drei Bankfilialen. ThingsBoard CE
läuft lokal per Docker auf dem Mac und verbindet die Filialen. Fehlende Häuser
übernimmt ein Python-Simulator, der dieselbe Logik wie die Firmware verwendet.

| Filiale | Person     | Use Case                                 |
|---------|------------|------------------------------------------|
| 1       | Michael    | Einbruch (Bewegungsmelder)               |
| 2       | Benjamin   | Überfall, stiller Alarm (Knopf)          |
| 3       | Christophe | Gasangriff (Gassensor)                   |

Jedes Haus kennt alle Reaktionen. Die Filialnummer wird nur in der Konfiguration gesetzt.

## Start von Null (macOS)

Voraussetzungen: Homebrew, Docker Desktop, Python 3.

```bash
brew install arduino-cli
git clone <repo> iot-bank && cd iot-bank
cp .env.example .env                 # TB_ADMIN_PASSWORD eintragen
make setup                           # venv, ThingsBoard, Geräte/Rule Chain/Dashboard, secrets.h
# firmware/bank/secrets.h: WLAN_SSID und WLAN_PASSWORT eintragen
make flashen                         # Haus per USB anschließen
make monitor                         # Serieller Monitor, Befehl "hilfe"
make sim BANKS="1 2"                 # die anderen beiden Filialen simulieren
```

Dashboard: <http://localhost:8080>, Login `zentrale@bank.local` mit dem Passwort aus `.env`,
dann Dashboards → **Bankverbund**.

Das Haus braucht die **LAN-IP des Macs** (nicht `localhost`). `make secrets` trägt sie aus
`ipconfig getifaddr en0` in `secrets.h` ein. Mac und Haus müssen im selben WLAN sein.

## Wichtige Befehle

```
make hilfe          alle Befehle
make tb-start       ThingsBoard starten        make tb-stopp   stoppen (Daten bleiben)
make tb-setup       ThingsBoard-Objekte neu anlegen/aktualisieren (idempotent), Export nach thingsboard/export/
make kompilieren    Firmware bauen             make test       Unit-Tests der Logik
```

Filialnummer am Haus umschalten (zum Testen mit nur einem Haus): im Seriellen Monitor
`bank 1`, `bank 2` oder `bank 3` eingeben. Die Nummer wird gespeichert, das Haus startet neu.

## Feste Versionen

| Teil | Version | festgelegt in |
|------|---------|---------------|
| arduino-cli | 1.6.1 (Homebrew) | – |
| ESP32 Arduino Core | 3.1.3 (von Keyestudio empfohlen) | `firmware/*/sketch.yaml` |
| Adafruit NeoPixel / LiquidCrystal I2C / PubSubClient / ArduinoJson / MFRC522_I2C | 1.16.0 / 1.1.2 / 2.8.0 / 7.4.3 / 1.0.0 | `firmware/bank/sketch.yaml` |
| ThingsBoard CE | `thingsboard/tb-node:4.3.1.9` | `thingsboard/docker-compose.yml` |
| PostgreSQL | `postgres:18` | `thingsboard/docker-compose.yml` |
| Python-Pakete | paho-mqtt 2.2.0, requests 2.34.2, pytest 9.2.0 | `requirements.txt` (eigene `.venv`) |

arduino-cli legt die Profil-Versionen getrennt ab. Die Arduino IDE und andere Projekte
werden dadurch nicht verändert.

## Ordner

```
firmware/bank/            gemeinsame Firmware (bank.ino, config.h, secrets.h.example, sketch.yaml)
firmware/bank/src/core/   BankCore: komplette Logik in reinem C++
firmware/gasalarm_original/  ursprünglicher Gasalarm-Sketch (Ausgangspunkt)
native/                   baut BankCore als Bibliothek für Mac (Tests, Simulator)
sim/                      Simulator (MQTT wie das Haus, Logik über ctypes)
tools/                    Provisionierung von ThingsBoard über die REST API
thingsboard/              docker-compose.yml, export/ (Rule Chain, Geräteprofil, Dashboard als JSON)
tests/                    Unit-Tests der Logik
```

**Kollegen und Tests: [ANLEITUNG.md](ANLEITUNG.md)** (kompakt: Haus einrichten, alle Fälle testen).

Weitere Dokumente: [ARCHITEKTUR.md](ARCHITEKTUR.md), [NÄCHSTE_SCHRITTE.md](NÄCHSTE_SCHRITTE.md).
