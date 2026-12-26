# Nächste Schritte

Stand: 26.12.2026. Der Code liegt auf dem Branch `worktree-bank-projekt` im Ordner
`~/Documents/iot-bank/.claude/worktrees/bank-projekt`, nur lokal, **nicht gepusht**.

> Achtung: `.env` (Tokens, Zentrale-Passwort) und `firmware/bank/secrets.h` sind nicht eingecheckt
> und liegen nur in diesem Ordner. Vor dem Löschen des Worktrees beide Dateien sichern bzw. in den
> Hauptordner kopieren. Die ThingsBoard-Daten liegen im Docker-Volume `iot-bank_postgres-data`.

## 1. Was fertig ist und wie es getestet wurde

Legende: **[Haus]** am echten KS5009 ausgeführt, **[TB]** gegen das laufende ThingsBoard mit MQTT-Clients bzw. dem Simulator ausgeführt, **[Unit]** native Unit-Tests der Firmware-Logik, **[Build]** nur kompiliert, **[ungetestet]**.

Am Haus (26.12.2026, über den iPhone-Hotspot) **getestet** [Haus]:
- Firmware geflasht.
- WLAN verbunden (RSSI −50 dBm).
- MQTT zu ThingsBoard verbunden. In ThingsBoard erscheinen bank3 `active=true`, `quelle=esp32` und Telemetrie.
- Geldstand 80 % aus dem Shared Attribute übernommen.
- Ohne die anderen Filialen gilt korrekt die höchste Stufe.
- Serieller Befehl `karte 3` hat einen Einbruch quittiert.
- Alles Weitere am Haus ist noch ungetestet (siehe 2.3).

Am Haus gefunden und behoben:
- **Fehlalarm Einbruch direkt nach dem Start.** Ohne Netz gilt sofort die höchste Stufe, und der PIR liefert beim Einschalten HIGH. Der PIR wird jetzt nach dem Start 30 s ignoriert.
- **Heim-WLAN (UPC-Router).** Der ESP32 sieht es nur mit −83 bis −85 dBm. Die Anmeldung scheitert (Grund 2 AUTH_EXPIRE bzw. 201). Lösung: iPhone-Hotspot oder das Haus näher an den Router stellen.
- **iPhone-Hotspot.** Im Namen steht das typografische `’` (U+2019), und „iPhone“ wird mit großem P geschrieben. „Kompatibilität maximieren“ muss an sein (2,4 GHz). Im Hotspot hat der Mac eine andere IP (zuletzt 172.20.10.11). Nach jedem Netzwechsel `make secrets` und `make flashen` ausführen.
- **Diagnose:**
  - Die Firmware zeigt beim WLAN-Abbruch den Grund an.
  - `firmware/wlan_scan` listet alle 2,4-GHz-Netze mit Signalstärke.
  - Mit `.venv/bin/python tools/seriell.py --sekunden 30 --befehl status` liest man den Monitor mit und schickt Befehle.

| Bereich | Stand | Test |
|---------|-------|------|
| Werkzeuge: arduino-cli 1.6.1, Docker, Python-venv mit festen Versionen | fertig | – |
| Originalsketch `firmware/gasalarm_original` mit Profil | kompiliert (343 KB) | [Build] |
| ThingsBoard CE 4.3.1.9 per Docker Compose, Postgres-Port nicht veröffentlicht | läuft | [TB] |
| Provisionierung `tools/tb_setup.py`: Tenant, Login, Rule Chain, Geräteprofil, Geräte und Tokens, Asset Zentrale, Dashboard, Export | fertig, mehrfach ausgeführt (idempotent) | [TB] |
| Verteilung des Zustands `b1..b3` an alle Häuser | Push kommt bei allen drei an | [TB] |
| Online-Status `on1..on3`, Offline nach 15 s | gemessen 15,4 s, Alarm „Ausfall“ wird angelegt und aufgehoben | [TB] |
| „Alle auf höchste Stufe“ über das Asset Zentrale | `alleHoechste` kommt an allen Geräten an | [TB] |
| Ersatzfreigabe wird nach Ende des Überfalls zurückgesetzt | ja | [TB] |
| Alarm Gasangriff anlegen und aufheben | ja | [TB] |
| Überfall komplett mit 3 simulierten Filialen: F2 still, F1/F3 Alarm, zwei Karten, Alarm CRITICAL angelegt und aufgehoben | ja | [TB] |
| Dashboard „Bankverbund“ (11 Widgets, 5 Aliase) | gespeichert, Alias-Abfrage liefert Live-Werte | [TB] per REST, **optisch nicht geprüft** (Browser-Erweiterung war nicht verbunden) |
| BankCore-Logik: alle Punkte des Konzepts | 30 Tests grün; Gegenprobe mit eingebautem Fehler schlägt an | [Unit] |
| Firmware `firmware/bank` | kompiliert ohne eigene Warnungen (976 KB, 74 %) | [Build] |
| Simulator `sim/simulator.py` | läuft gegen ThingsBoard | [TB] |
| README, ARCHITEKTUR, diese Datei | fertig | – |

Folgende Abläufe sind **nur** als Unit-Tests der Logik geprüft, nicht end-to-end über ThingsBoard:
- Einbruch,
- Gas mit 10 s gasfrei und Karte,
- Gas übersteuert die höchste Stufe,
- Überfall bei Ausfall eines Hauses mit Ersatzfreigabe,
- Ausfall von ThingsBoard,
- Neustart mit gespeichertem Zustand,
- Geldstand-Stufen.

Die automatisierten Integrationstests (Phase 5) wurden auf deinen Wunsch **nicht** gebaut.

## 2. Was fehlt oder ungetestet ist

### 2.1 WLAN eintragen und flashen [ungetestet]
```bash
cd ~/Documents/iot-bank      # bzw. der Worktree
# firmware/bank/secrets.h öffnen: WLAN_SSID und WLAN_PASSWORT eintragen
# (Tokens und TB_HOST=192.168.0.249 sind schon eingetragen; IP prüfen: ipconfig getifaddr en0)
make flashen                 # Port wird automatisch gesucht, sonst: make flashen PORT=/dev/cu.usbserial-XXX
make monitor
```
Erwartet im Monitor:
```
=== Bankfiliale 3 startet (Token gesetzt) ===
WLAN: verbinde mit ... 
MQTT: verbinde 192.168.0.249:1883 als bank3 (IP 192.168.0.x) ... ok
[F3] Stufe=HOECHSTE Geld=80% ...
```
`HOECHSTE` ist richtig, solange Filiale 1 und 2 offline sind. Startest du `make sim BANKS="1 2"`, wird F3 wegen 80 % Geld trotzdem `HOECHSTE` bleiben. Mit `geld 20` im Monitor oder über das Dashboard geht sie auf `NIEDRIG`.

Kommt `MQTT ... fehlgeschlagen (rc=-2)`, ist ThingsBoard vom Haus aus nicht erreichbar. Mögliche Ursachen: falsche IP, macOS-Firewall, Gäste-WLAN. Kommt `rc=5`, ist der Token falsch.

Hinweis: Läuft das echte Haus als bank3, darf der Simulator nicht gleichzeitig bank3 simulieren.

### 2.2 RFID-UIDs auslesen [ungetestet]
1. Karte an den Leser halten. Der Monitor zeigt `RFID: unbekannte Karte UID=AB:CD:EF:12`.
2. In `firmware/bank/secrets.h` als `#define KARTE_F3 "..."` (bzw. F1/F2) eintragen. Erledigt für F3: Karte `04:5B:…` wurde viermal mit gleicher UID gelesen [Haus], die Zuordnung als Filiale 3 ist noch nicht bestätigt.
3. `make flashen`.
4. Erneut vorhalten. Erwartet: `RFID: Karte Filiale 3 (UID=...)`.

Ohne Karte lässt sich im Monitor `karte 3` eingeben.

### 2.3 Handtests am Haus (optional, Reihenfolge)
Vorher: `make sim BANKS="1 2"` in einem zweiten Terminal und das Dashboard im Browser öffnen.

| # | Aktion | erwartet am Haus | erwartet im Dashboard / Simulator |
|---|--------|------------------|-----------------------------------|
| 1 | Monitor: `geld 20` | LED grün, Tür und Fenster auf, LCD `F3 NIEDRIG` | Filialen: F3 NIEDRIG |
| 2 | Taster 1 (GPIO16) halten | Sirene 800/1200 Hz, rot blinkend, Lüfter, Tür und Fenster auf | Alarm Gasangriff, Sim F1/F2 „WARNUNG F3“ |
| 3 | loslassen, sofort Karte | LCD `Warte gasfrei`, Alarm bleibt | – |
| 4 | nach 10 s Karte | Ruhe, Lüfter aus | Alarm Gasangriff aufgehoben |
| 5 | Dashboard „alle auf höchste Stufe“ an, dann Taster 1 | Stufe HOECHSTE, Tür zu. Bei Gas trotzdem **auf** | – |
| 6 | Taster 2 (GPIO27, Überfall) | **nichts** am Haus | Alarm Überfall CRITICAL, Sim F1/F2 `UEBERFALL F3` |
| 7 | Sim: `1 karte`, dann `2 karte` | – | Überfall aufgehoben |
| 8 | Sim: `1 knopf` | 2000-Hz-Piepser, LCD `UEBERFALL F1` | – |
| 9 | Karte F3 am Haus, Sim `2 karte` | Ruhe | aufgehoben |
| 10 | Monitor `geld 80`, vor dem PIR bewegen | 600 Hz 500/500, Tür und Fenster zu | Alarm Einbruch |
| 11 | Sim: `2 ausfall` | nach etwa 15 s Stufe HOECHSTE | Alarm Ausfall, Status OFFLINE |
| 12 | WLAN-Router aus oder `make tb-stopp` | sofort HOECHSTE, LCD `OFFLN`. Gas funktioniert weiter | – |
| 13 | Während eines Überfalls Stecker ziehen und wieder einstecken | Alarmzustand kommt aus dem NVS zurück | – |

### 2.4 Bekannte Grenzen
- `mqtt.connect()` blockiert bei unerreichbarem ThingsBoard bis etwa 1 s (TCP-Timeout) plus bis 2 s (CONNACK), und zwar alle 5 s. In dieser Zeit reagiert Gas verzögert. Verbesserung: Netzwerk in eine eigene FreeRTOS-Task auf Core 0 legen.
- Ersatzfreigabe: Wird sie in den 5 s nach dem Ende eines Überfalls gesetzt und startet direkt ein neuer, könnte sie noch gelten.
- Der Simulator ist für Handtests gedacht. Das Zeitverhalten des ESP32 (WLAN-Abbrüche) bildet er nur grob ab.

## 3. Anleitung für Michael (Filiale 1) und Benjamin (Filiale 2)

> Kompakte Fassung mit Testtabelle: **ANLEITUNG.md**. Hinweis: Die Karten-UIDs stehen jetzt als `KARTE_F1..3` in `secrets.h`, nicht mehr in `config.h`.

Voraussetzung: euer Haus muss den Rechner mit ThingsBoard erreichen.
- Gleiches WLAN wie der Mac: das klappt so, wie es ist.
- Bei euch zu Hause: ThingsBoard muss öffentlich erreichbar sein, siehe ARCHITEKTUR.md „Cloud“. Das ist noch offen.

```bash
# macOS: brew install arduino-cli   |   Linux: curl -fsSL https://raw.githubusercontent.com/arduino/arduino-cli/master/install.sh | sh
git clone <repo> iot-bank && cd iot-bank
cp firmware/bank/secrets.h.example firmware/bank/secrets.h
```
In `secrets.h` eintragen:
- euer WLAN,
- `TB_HOST` (IP des ThingsBoard-Rechners),
- die Tokens. Christophe gibt sie euch aus seiner `.env`, per Direktnachricht und nicht ins Repo.

Dann in `firmware/bank/config.h` setzen: `#define BANK_NR_STANDARD 1` (Michael) bzw. `2` (Benjamin).

```bash
arduino-cli compile --profile ks5009 firmware/bank        # lädt beim ersten Mal ca. 3 GB (Core 3.1.3)
arduino-cli board list                                      # Port finden
arduino-cli upload --profile ks5009 -p <PORT> firmware/bank
arduino-cli monitor -p <PORT> -c baudrate=115200
```
Erwartet: `MQTT: ... als bank1 ... ok`. Danach eure Karten-UID auslesen (2.2) und an Christophe schicken, damit alle drei Häuser alle Karten kennen.

Unter Linux ist der Port meist `/dev/ttyUSB0`. Gegebenenfalls `sudo usermod -aG dialout $USER` ausführen und neu anmelden.

## 4. Test mit allen 3 echten Häusern

1. Auf dem Mac: `make tb-start`. Den Simulator **nicht** starten.
2. Alle drei Häuser einschalten. Im Dashboard sind alle `online`.
3. In `config.h` alle drei Karten-UIDs eintragen und auf alle Häuser flashen.
4. Die Handtests aus 2.3 mit echten Häusern statt Simulator wiederholen:
   - Gas an Haus 3,
   - Einbruch an Haus 1 (Geld über 70 %),
   - Überfall an Haus 2: Quittung mit den Karten an Haus 1 **und** Haus 3.
5. Ausfall: Haus 1 vom Strom trennen. Nach etwa 15 s gehen Haus 2 und 3 auf HOECHSTE.
6. Überfall an Haus 2, während Haus 1 aus ist:
   - Karte an Haus 3,
   - im Dashboard „Ersatzfreigabe Überfall Filiale 2“ einschalten,
   - erwartet: Der Alarm endet.
7. `make tb-stopp`: Alle Häuser gehen auf HOECHSTE, ein Überfall bleibt bestehen. Nach `make tb-start` (dauert etwa 1 min) verbinden sich alle wieder.

## 5. Offene Entscheidungen und Annahmen

- **ESP32 Core 3.1.3** statt der neuesten 3.3.13, weil die Keyestudio-Doku 3.1.3 ausdrücklich empfiehlt.
- **„Voll“** bedeutet über 70 %, also dieselbe Schwelle wie die höchste Stufe. Damit sind die Regeln „alle voll“ und „kann nicht abgeben“ immer zugleich mit der höchsten Stufe erfüllt. Sie werden als `allesVoll` angezeigt.
- **Türen je Stufe:**
  - niedrig: Tür und Fenster auf,
  - mittel: Tür auf, Fenster zu,
  - höchste: beides zu.
- **Taster:** Taster 2 (GPIO27) ist der Überfallknopf, Taster 1 (GPIO16) die Gas-Demo wie im Originalsketch. Die Doku sagt nicht, welcher links bzw. rot ist. Bei Bedarf in `config.h` tauschen.
- **RFID-Reset-Pin GPIO4:** von der Bibliothek verlangt, laut Doku unbelegt (Annahme). Keyestudio nutzt eine eigene Variante der Bibliothek. Hier wird `MFRC522_I2C 1.0.0` aus dem Arduino-Index verwendet, gleiche Codebasis (arozcan).
- **Karten:** Nur die Karte der **eigenen** Filiale am **eigenen** Haus zählt. Fremde Karten werden ignoriert.
- **PIR:** nur bei höchster Stufe scharf. Nach dem Quittieren eines Einbruchs 30 s gesperrt, damit man das Haus verlassen kann.
- **Gas:** wird in jedem Haus erkannt, nicht nur in Filiale 3. Sicherheitsregel: der Sensor wird die ersten 20 s nach dem Start ignoriert (Aufwärmen), der Demo-Taster nicht.
- **Unbekannte oder nie gemeldete Filialen** gelten als offline. Deshalb geht ein Haus ohne die anderen auf die höchste Stufe.
- **Ersatzfreigabe:** ein Schalter je Filiale. Er gilt nur während eines Überfalls und ersetzt nur Filialen, die offline sind. Sind beide anderen offline, reicht die Freigabe allein.
- **Stiller Alarm:** Die überfallene Filiale zeigt nichts. Der Serielle Monitor protokolliert das Ereignis trotzdem, er dient nur zur Diagnose.
- **Licht bei Überfall** in den anderen Filialen: violett blinkend. **Warnung:** orange, Piepser 2000 Hz für 150 ms.
- **ThingsBoard-Login:** Tenant „Bankverbund“, `zentrale@bank.local`. Das Passwort wurde zufällig erzeugt und steht in `.env`. Du kannst es im ThingsBoard-Profil ändern und dann in `.env` nachziehen. Auch das Sysadmin-Passwort ist noch `sysadmin`, bitte ändern.
- **Offen:** On-Premise auf dem Mac oder Cloud bzw. VPS, wenn die Häuser nicht im selben WLAN stehen.
- **Offen:** Push und Merge auf `main` macht ihr selbst. Branch: `worktree-bank-projekt`.

## 6. Folgeprompt für eine neue Sitzung

```
Projekt: ~/Documents/iot-bank/.claude/worktrees/bank-projekt, Branch worktree-bank-projekt
(oder nach Merge ~/Documents/iot-bank; dann .env und firmware/bank/secrets.h mitkopieren). Uni-Gruppenprojekt, 3 Keyestudio KS5009 ESP32-Häuser als Bankfilialen,
ThingsBoard CE 4.3.1.9 per Docker auf meinem Mac). Lies zuerst README.md, ARCHITEKTUR.md und
NÄCHSTE_SCHRITTE.md, dort steht der komplette Stand, alle Annahmen und was getestet ist.
Nichts pushen ohne mich zu fragen.
Regeln: Versionen bleiben fest (sketch.yaml, docker-compose.yml, requirements.txt), Geheimnisse nur in
.env und firmware/bank/secrets.h, Texte auf Deutsch mit Umlauten, nichts als getestet behaupten,
was nicht ausgeführt wurde (getrennt: am Haus / gegen ThingsBoard / Unit / ungetestet).
Keine automatisierten Integrationstests bauen (habe ich abgelehnt).
Start: `make tb-start`, Dashboard http://localhost:8080 (Login in .env).
Nächste Aufgaben:
1. Mit mir die Firmware auf mein Haus flashen (make flashen, make monitor), WLAN trage ich selbst
   in firmware/bank/secrets.h ein; RFID-UIDs auslesen und in config.h eintragen.
2. Mich durch die Handtests aus NÄCHSTE_SCHRITTE.md Abschnitt 2.3 führen, Ergebnisse dort eintragen.
3. Dashboard im Browser prüfen und Widgets bei Bedarf in tools/dashboard.py anpassen
   (danach make tb-setup, Export liegt in thingsboard/export/).
4. Optional: Netzwerk in der Firmware in eine eigene FreeRTOS-Task verschieben (siehe 2.4).
NÄCHSTE_SCHRITTE.md laufend aktualisieren.
```
