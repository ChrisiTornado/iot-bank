# Architektur (4+1 View Model)

## Überblick

- 3 Filialen = 3 ESP32-Häuser (KS5009). Eine gemeinsame Firmware, die Filialnummer kommt aus der Konfiguration oder dem NVS.
- ThingsBoard CE ist die Zentrale: MQTT-Broker, Speicher, Rule Engine, Alarme und Dashboard.
- Die Häuser sprechen nie direkt miteinander. Jedes Haus sendet seinen Zustand, die Rule Chain verteilt ihn als Shared Attribute `b1`, `b2`, `b3` an alle.
- Jede Entscheidung trifft jedes Haus selbst, mit derselben Logik (`BankCore`). Deshalb arbeitet Gas auch ohne Netz, und bei Verbindungsverlust geht das Haus selbst auf die höchste Stufe.
- Fehlende Häuser ersetzt der Simulator. Er nutzt dieselbe `BankCore`-Logik über ctypes.

## 1. Use-Case-Sicht (+1)

```mermaid
flowchart LR
  T([Täter / Einbrecher]) --> UC1
  T --> UC2
  M([Mitarbeiter Filiale]) --> UC2
  M --> UC4
  G([Gas]) --> UC3
  Z([Zentrale im Dashboard]) --> UC5
  Z --> UC6
  Z --> UC7
  Z --> UC8

  subgraph Filiale
    UC1[Einbruch erkennen<br/>PIR, nur bei höchster Stufe]
    UC2[Überfall melden<br/>roter Knopf, still]
    UC3[Gasangriff erkennen<br/>immer lokal]
    UC4[Alarm quittieren<br/>RFID-Karte]
  end
  subgraph Zentrale
    UC5[Geldstand ändern]
    UC6[Alle auf höchste Stufe]
    UC7[Ersatzfreigabe bei Ausfall]
    UC8[Status, Alarme, Verlauf ansehen]
  end
```

| Fall | Auslöser | betroffene Filiale | andere Filialen | Ende |
|------|----------|--------------------|-----------------|------|
| Einbruch (Major) | PIR bei höchster Stufe | 600 Hz 500/500 ms, Licht, Tür und Fenster zu | kurzer Piepser, LCD „WARNUNG Fx / Einbruch“ | eigene Karte |
| Gasangriff (Major) | MQ2 (nach 20 s Aufwärmen) oder Demo-Taster | 800/1200 Hz alle 250 ms, Lüfter, Tür und Fenster **auf** | kurzer Piepser, LCD „WARNUNG Fx / Gasangriff“ | eigene Karte, frühestens 10 s nach dem letzten Gas |
| Überfall (Critical) | Knopf | **nichts** (kein Ton, kein Licht, keine Anzeige) | 2000 Hz alle 100 ms, LCD „UEBERFALL Fx“ | Karten **beider** anderen Filialen. Ist eine offline: verbleibende Karte + Ersatzfreigabe |

Sicherheitsstufen (Geldstand simuliert): unter 30 % niedrig (Tür und Fenster auf), 30 bis 70 % mittel (Fenster zu), über 70 % höchste (alles zu, PIR scharf).
Die höchste Stufe gilt außerdem, wenn:
- alle Filialen voll sind,
- die Zentrale es befiehlt,
- eine andere Filiale offline ist,
- die eigene Verbindung fehlt.

Gas hat Vorrang vor allem.

## 2. Logische Sicht

```mermaid
classDiagram
  class BankCore {
    +setFiliale(n, Filiale)
    +setOnline(n, bool)
    +setAlleHoechste(bool)
    +setFreigabe(bool)
    +setGeld(prozent)
    +schritt(Eingaben)
    +aus() Ausgaben
    +eigene() Filiale
    +sichern() Persist
    +laden(Persist)
  }
  class Filiale { geld; gas; einbruch; ueberfall; ueberfallId; ack[1..3]; online }
  class Eingaben { jetztMs; gasSensor; gasDemo; bewegung; knopf; karte; cloud }
  class Ausgaben { stufe; tuerAuf; fensterAuf; luefter; pirScharf; ton; licht; zeile1; zeile2 }
  class Persist { Alarme; ueberfallId; naechsteId; ack; andere Filialen }
  BankCore --> Filiale : kennt 3
  BankCore ..> Eingaben
  BankCore ..> Ausgaben
  BankCore ..> Persist
  class Firmware_bank_ino { Hardware; WLAN/MQTT; NVS; Serielle Befehle }
  class Simulator_SimBank { MQTT; Konsole }
  Firmware_bank_ino --> BankCore
  Simulator_SimBank --> BankCore : ctypes
```

ThingsBoard-Objekte:
- **Tenant** „Bankverbund“ mit Tenant-Admin `zentrale@bank.local` (Login der Zentrale).
- **Geräteprofil** „Bank“ mit Rule Chain „Bankverbund“.
- **Geräte** `bank1`, `bank2`, `bank3`, jeweils mit Serverattribut `inactivityTimeout=15000`.
- **Asset** „Zentrale“ mit dem Attribut `alleHoechste`.
- **Shared Attributes je Gerät:**
  - `b1`, `b2`, `b3`: Zustand der Filialen, von der Rule Chain verteilt.
  - `on1`, `on2`, `on3`: online oder offline.
  - `alleHoechste`.
  - `freigabe` (Ersatzfreigabe).
  - `geld` (aus dem Dashboard).
- **Alarmtypen:** `Gasangriff` (MAJOR), `Einbruch` (MAJOR), `Überfall` (CRITICAL), `Ausfall` (WARNING).

Regeln für den Überfall:
- Jeder Überfall bekommt eine fortlaufende `ueberfallId`.
- Quittiert Filiale X mit ihrer Karte, setzt sie bei sich `ackN = ueberfallId`.
- Die überfallene Filiale beendet den Alarm erst, wenn bei allen anderen Filialen `ack<eigeneNr>` passt. Eine offline-Filiale gilt stattdessen als bestätigt, wenn `freigabe=true` ist.
- Neue Ids sind immer größer als alle bekannten Quittungen. Das gilt auch, wenn der NVS gelöscht wurde.

## 3. Entwicklungssicht

```mermaid
flowchart TB
  subgraph Repo
    core[firmware/bank/src/core/BankCore.cpp/.h<br/>reines C++]
    ino[firmware/bank/bank.ino<br/>config.h, secrets.h]
    nat[native/bank_c_api.cpp + Makefile<br/>libbankcore.dylib]
    sim[sim/simulator.py, sim/bankcore.py]
    tests[tests/test_core.py]
    tools[tools/tb_setup.py, rulechain.py, dashboard.py, tblib.py]
    exp[thingsboard/export/*.json]
    dc[thingsboard/docker-compose.yml]
  end
  core --> ino
  core --> nat --> sim
  nat --> tests
  tools -->|REST API| TB[(ThingsBoard)]
  tools --> exp
  dc --> TB
```

- **Firmware:** `arduino-cli compile --profile ks5009` mit festen Versionen aus `sketch.yaml`.
- **Logik:** ohne Hardware testbar. `make test` baut `libbankcore.dylib` mit clang++ (`-Wall -Wextra -Werror`).
- **ThingsBoard als Code:** `tools/tb_setup.py` ist idempotent. Rule Chain und Dashboard stehen als Python-Daten im Repo, der JSON-Export liegt zusätzlich unter `thingsboard/export/`.
- **Geheimnisse:** `secrets.h` und `.env` stehen in `.gitignore`. Die Vorlagen heißen `*.example`.

## 4. Prozesssicht

Hauptschleife des ESP32 (kein blockierendes `delay`):

```mermaid
flowchart LR
  A[Serielle Befehle] --> B[Taster entprellen, PIR, MQ2, RFID alle 150 ms]
  B --> C[BankCore.schritt]
  C --> D[Servos, Lüfter, Ton, LEDs, LCD nur bei Änderung]
  D --> E{Zustand geändert?}
  E -- ja --> F[NVS speichern + sofort senden]
  E -- nein --> G{5 s vorbei?}
  G -- ja --> H[Lebenszeichen senden]
  F --> I[WLAN/MQTT: Wiederverbinden alle 10 s / 5 s, mqtt.loop]
  G -- nein --> I
  H --> I
```

Überfall (getestet mit 3 simulierten Filialen gegen ThingsBoard):

```mermaid
sequenceDiagram
  participant F2 as Filiale 2
  participant TB as ThingsBoard Rule Chain
  participant F1 as Filiale 1
  participant F3 as Filiale 3
  F2->>F2: Knopf, ueberfall=true, id=7 (still)
  F2->>TB: Telemetrie {ueberfall:true, ueberfallId:7}
  TB->>TB: Alarm "Überfall" CRITICAL anlegen
  TB-->>F1: Shared b2 {ueberfall:true, id:7}
  TB-->>F3: Shared b2
  F1->>F1: 2000-Hz-Piepser, LCD UEBERFALL F2
  F1->>F1: eigene Karte, ack2=7
  F1->>TB: Telemetrie {ack2:7}
  TB-->>F2: Shared b1 {ack2:7}
  F3->>TB: Karte, Telemetrie {ack2:7}
  TB-->>F2: Shared b3 {ack2:7}
  F2->>F2: beide Bestätigungen, ueberfall=false
  F2->>TB: Telemetrie {ueberfall:false}
  TB->>TB: Alarm "Überfall" aufheben, freigabe=false
```

Ausfall eines Hauses:

```mermaid
sequenceDiagram
  participant F3 as Filiale 3
  participant TB as ThingsBoard
  participant F1 as Filiale 1 / 2
  F3--xTB: keine Lebenszeichen mehr
  Note over TB: nach 15 s Inactivity Event<br/>(Prüfintervall 1 s)
  TB->>TB: Alarm "Ausfall"
  TB-->>F1: Shared on3=false
  F1->>F1: höchste Stufe
  F3->>TB: wieder da (Activity Event)
  TB-->>F1: on3=true, Alarm "Ausfall" aufgehoben
```

Ausfall von ThingsBoard bzw. der Verbindung:
- Das Haus erkennt die fehlende MQTT-Verbindung (TCP-Abbruch oder Keepalive nach 10 s) und geht sofort lokal auf die höchste Stufe.
- Gas reagiert weiter lokal und öffnet Tür und Fenster.
- Einbruch und Gas lassen sich lokal mit der Karte quittieren.
- Ein Überfall bleibt bestehen, weil die Quittungen der anderen nur über die Cloud ankommen.
- Nach der Wiederverbindung fordert das Haus alle Shared Attributes neu an.

## 5. Physische Sicht

```mermaid
flowchart LR
  subgraph WLAN
    H1[ESP32 Haus 1<br/>Michael]
    H2[ESP32 Haus 2<br/>Benjamin]
    H3[ESP32 Haus 3<br/>Christophe, USB am Mac]
  end
  subgraph Mac[MacBook, Docker]
    TBN[thingsboard/tb-node:4.3.1.9<br/>:8080 HTTP, :1883 MQTT]
    PG[(postgres:18<br/>nur internes Netz)]
    SIM[Simulator .venv]
  end
  B[Browser Zentrale] -->|HTTP 8080, Login| TBN
  H1 -->|MQTT 1883, Token| TBN
  H2 -->|MQTT| TBN
  H3 -->|MQTT über LAN-IP| TBN
  SIM -->|MQTT localhost| TBN
  TBN --> PG
```

KS5009-Pins laut offizieller Keyestudio-Doku (<https://docs.keyestudio.com/projects/KS5009/en/latest/>, Arduino-Lektionen):

| Bauteil | Pin | Lektion |
|---------|-----|---------|
| MQ2 Gas (LOW = Gas) | 23 | 8.2 Dangerous Gas Alarm |
| PIR (HIGH = Bewegung) | 14 | 3.1 Read the PIR Motion Sensor |
| Taster 1 / 2 (LOW = gedrückt) | 16 / 27 | 2.1 Read the Button |
| RFID MFRC522, I2C 0x28 (SDA 21, SCL 22) | – | 10 Open the Door |
| LCD1602 I2C 0x27 | – | 10, 8.2 |
| SK6812 (4 Stück) | 26 | 6.1 Control SK6812 |
| Summer | 25 | 8.2 |
| Lüfter INA / INB | 19 / 18 | 7.1 Control the Fan |
| Servo Fenster / Tür | 5 / 13 | 5.1 Control the Door |
| gelbe LED | 12 | 13.2 IoT Smart Home |

## Übertragungsrhythmus und Datenmengen

| Nachricht | Richtung | wann | Größe (Nutzdaten) |
|-----------|----------|------|-------------------|
| Telemetrie (Zustand = Lebenszeichen) | Haus → TB | alle 5 s und sofort bei Änderung | ca. 250 B (gemessen 248 B), mit MQTT-Kopf und Topic ca. 275 B |
| `bN` (Zustand einer Filiale) | TB → jedes Haus | nur bei Änderung (Save Attributes „nur bei Wertänderung“) | ca. 110 B (gemessen 108 B) |
| `onN`, `alleHoechste`, `freigabe`, `geld` | TB → Haus | bei Änderung | unter 30 B |
| Attributanfrage | Haus → TB → Haus | nach jeder (Wieder-)Verbindung | ca. 70 B / ca. 450 B Antwort |
| MQTT PINGREQ | Haus → TB | Keepalive 10 s (entfällt praktisch, da alle 5 s gesendet wird) | 2 B |

- Pro Haus und Tag etwa 17 280 Telemetrienachrichten, also rund 4,8 MB. Bei drei Häusern sind das rund 14 MB pro Tag in PostgreSQL. Dazu kommen Alarme, die kaum ins Gewicht fallen.
- Die Datenrate ist sehr gering, etwa 55 B/s pro Haus. Engpass ist die Reaktionszeit, nicht die Bandbreite.
- Offline-Erkennung nach 15 bis 16 s. Die Einstellungen sind in `docker-compose.yml` dokumentiert und in der `thingsboard.yml` des Images geprüft:
  - `DEFAULT_INACTIVITY_TIMEOUT=15`
  - `DEFAULT_STATE_CHECK_INTERVAL=1` (Standard 60 s)
  - `TB_TRANSPORT_SESSIONS_INACTIVITY_TIMEOUT=15000`
  - `TB_TRANSPORT_SESSIONS_REPORT_TIMEOUT=1000`
  - zusätzlich das Serverattribut `inactivityTimeout=15000` (ms) je Gerät.
- Gemessen wurde 15,4 s zwischen der letzten Aktivität und `inactivityAlarmTime`.

## ThingsBoard: On-Premise oder Cloud

**Jetzt: On-Premise (Docker auf dem Mac)**
- Kostenlos, Daten bleiben lokal, volle Kontrolle über die Inaktivitäts-Einstellungen.
- Läuft nur, solange der Mac läuft. Alle Häuser müssen ihn per LAN-IP erreichen, also im selben Netz sein.
- Die IP kann sich ändern. Abhilfe: feste DHCP-Reservierung oder `.local`-Name.

**Cloud: ThingsBoard Cloud (thingsboard.cloud, PE) oder eigener Server/VPS mit diesem Compose-File**
- Die Häuser können an verschiedenen Orten stehen. Das ist der realistische Fall für Michael und Benjamin zu Hause.
- Nötig sind dann MQTT über TLS (Port 8883) und ein öffentlicher Host statt der LAN-IP.
- Bei der gehosteten ThingsBoard Cloud sind Server-Einstellungen wie `DEFAULT_STATE_CHECK_INTERVAL` nicht frei wählbar. Ob dort 15 s erreichbar sind, ist **nicht geprüft**. Mit einem eigenen VPS gilt dieselbe Konfiguration wie hier.
- Wegen der Datenmenge kein Problem: wenige MB pro Tag.

Eine Bank würde die Zentrale on-premise in ihrem Rechenzentrum betreiben. Die Filialen hängen dann über VPN oder TLS daran. Die Architektur bleibt gleich, es ändern sich nur Host, Port und TLS.
