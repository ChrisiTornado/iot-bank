# Anleitung: Einrichten und Testen (kompakt)

Filiale 1 = Michael (Einbruch), 2 = Benjamin (Überfall), 3 = Christophe (Gas).
ThingsBoard läuft bei Christophe auf dem Mac. **Alle Häuser müssen im selben WLAN sein wie
dieser Mac** (2,4 GHz, z. B. Christophes iPhone-Hotspot mit „Kompatibilität maximieren“).

## 1. Christophe: Server starten

```bash
make tb-start                      # ThingsBoard (Docker), ca. 1 min
ipconfig getifaddr en0             # IP des Macs -> an Michael und Benjamin schicken
```
Außerdem per Direktnachricht schicken, nicht ins Repo: `TOKEN_BANK1..3` und die Karten-UIDs (`KARTE_F1..3`) aus `firmware/bank/secrets.h`.

Dashboard: <http://localhost:8080>, Login `zentrale@bank.local` (Passwort in `.env`) → Dashboards → **Bankverbund**.

## 2. Michael und Benjamin: Haus einrichten

```bash
brew install arduino-cli            # Linux: curl -fsSL https://raw.githubusercontent.com/arduino/arduino-cli/master/install.sh | sh
git clone <repo> iot-bank && cd iot-bank
cp firmware/bank/secrets.h.example firmware/bank/secrets.h
```
`firmware/bank/secrets.h` ausfüllen:

| Eintrag | Wert |
|---------|------|
| `WLAN_SSID`, `WLAN_PASSWORT` | WLAN, in dem auch der Mac ist. Name exakt, beim iPhone mit `’` und `iPhone` |
| `TB_HOST` | IP von Christophes Mac |
| `TOKEN_BANK1..3` | von Christophe |
| `KARTE_F1..3` | Karten-UIDs aller drei Filialen |

Flashen (das erste Mal lädt arduino-cli ca. 3 GB, das dauert einige Minuten):
```bash
arduino-cli board list                                   # Port finden, z. B. /dev/cu.usbserial-210 oder /dev/ttyUSB0
arduino-cli upload --profile ks5009 -p <PORT> firmware/bank   # kompiliert automatisch mit
arduino-cli monitor -p <PORT> -c baudrate=115200
```
Im Monitor `bank 1` (Michael) bzw. `bank 2` (Benjamin) eingeben. Die Nummer wird gespeichert und das Haus startet neu.
Erwartet: `WLAN: verbunden` und `MQTT: ... ok`. Im Dashboard ist eure Filiale dann `online`.

**Karte:** Jede 13,56-MHz-Karte geht, auch ein Studentenausweis oder ein NFC-Aufkleber. Karte auflegen, im Monitor erscheint
`RFID: unbekannte Karte UID=…`. Diese UID an Christophe schicken. Alle drei tragen dann alle drei UIDs in `secrets.h` ein und flashen neu.
Ohne Karte: im Monitor `karte 1` usw. eingeben.

**Fehler im Monitor:**

| Meldung | Bedeutung |
|---------|-----------|
| `Grund 201` | WLAN nicht gefunden: Name falsch oder nur 5 GHz |
| `Grund 2` / `15` | Signal zu schwach oder Passwort falsch |
| `MQTT … rc=-2` | Mac nicht erreichbar: IP falsch, anderes Netz, Firewall |
| `MQTT … rc=5` | Token falsch |

## 3. Testen

**Mit einem Haus** (z. B. Filiale 3 echt): die anderen beiden auf dem Mac simulieren.
```bash
make sim BANKS="1 2"        # Befehle: "1 bewegung", "2 knopf", "1 karte", "3 geld 80", "2 ausfall", "2 an", "status"
make monitor                # zweites Terminal: Haus mitlesen (Befehle: status, gas an/aus, karte 3, geld 20 ...)
```
**Mit drei Häusern:** keinen Simulator starten, statt der Sim-Befehle die echten Sensoren und Karten verwenden.

Vorher: Jedes Haus zeigt `online`. Mit Geld unter 70 % zeigt das LCD `NIEDRIG` oder `MITTEL`, sonst `HOECHSTE`.
Bei einem Ausfall gilt überall die höchste Stufe, das ist gewollt.

| # | Fall | Auslösen | Erwartet | Beenden |
|---|------|----------|----------|---------|
| 1 | **Gas** (F3) | Gas an den Sensor (nach 20 s Aufwärmen) oder Taster 1 halten oder `gas an` | F3: Sirene 800/1200 Hz, rot blinkend, Lüfter, Tür und Fenster **auf**. Andere: 1 Piepser, LCD `WARNUNG F3 Gasangriff`. Dashboard: Alarm *Gasangriff* | Gas weg, **10 s warten**, Karte F3. Zu früh: LCD `Warte gasfrei` |
| 2 | **Gas bei höchster Stufe** | Dashboard „alle auf höchste Stufe“ an, dann wie Test 1 | Tür und Fenster gehen trotzdem **auf** | wie Test 1, Schalter wieder aus |
| 3 | **Einbruch** (F1) | Geld F1 über 70 % (Dashboard oder `1 geld 80`), dann Bewegung am PIR oder `1 bewegung` | F1: 600 Hz 500/500 ms, Licht, Tür und Fenster zu. Andere: 1 Piepser, `WARNUNG F1 Einbruch`. Dashboard: *Einbruch* | Karte F1 (`1 karte`) |
| 4 | **Überfall** (F2) | Taster 2 an F2 oder `2 knopf` | F2: **nichts**. F1 und F3: 2000 Hz Piepser, LCD `UEBERFALL F2`. Dashboard: *Überfall* (Critical) | Karte F1 **und** Karte F3. Nach einer Karte: `quittiert`, der Alarm läuft weiter |
| 5 | **Ausfall** | F2 vom Strom trennen oder `2 ausfall` | nach ca. 15 s: F1 und F3 `HOECHSTE`, Dashboard F2 `OFFLINE`, Alarm *Ausfall* | Strom an bzw. `2 an` |
| 6 | **Überfall mit Ausfall** | F1 aus (`1 ausfall`), dann Überfall an F2 | F3 alarmiert | Karte F3 **plus** Dashboard „Ersatzfreigabe Überfall Filiale 2“ |
| 7 | **Cloud weg** | am Mac `make tb-stopp` | alle sofort `HOECHSTE`, LCD `OFFLN`. Gas geht weiter. Ein Überfall bleibt | `make tb-start`, die Häuser verbinden sich selbst neu |
| 8 | **Neustart** | während eines Alarms das Haus vom Strom trennen und wieder einstecken | Alarm ist wieder da (gespeichert) | wie beim jeweiligen Alarm |

Hängt ein alter Alarm fest: Im Monitor `speicher loeschen` löscht den gespeicherten Alarmzustand dieses Hauses.
