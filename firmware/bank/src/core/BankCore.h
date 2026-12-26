// BankCore: komplette Alarm- und Sicherheitslogik einer Filiale.
// Reines C++ ohne Arduino-Abhängigkeiten. Dieselbe Datei läuft
//   - auf dem ESP32 (firmware/bank),
//   - nativ auf dem Mac als Bibliothek für Unit-Tests und den Simulator (native/).
// Keine Zeitfunktionen, keine Hardware: alles kommt über Eingaben herein.
#pragma once
#include <stdint.h>
#include <stddef.h>

namespace bank {

constexpr uint8_t ANZAHL = 3;  // Filialen 1..3

enum Stufe : uint8_t { NIEDRIG = 0, MITTEL = 1, HOECHSTE = 2 };
enum Ton : uint8_t { TON_AUS = 0, TON_GAS = 1, TON_EINBRUCH = 2, TON_UEBERFALL = 3, TON_PIEP = 4 };
enum Licht : uint8_t { LICHT_NORMAL = 0, LICHT_GAS = 1, LICHT_EINBRUCH = 2, LICHT_UEBERFALL = 3,
                       LICHT_WARNUNG = 4 };

// Zustand einer Filiale, so wie er über ThingsBoard als Shared Attribute bN verteilt wird.
struct Filiale {
  bool bekannt;          // schon einmal empfangen
  bool online;           // laut ThingsBoard (onN), unbekannt = offline
  uint8_t geld;          // 0..100 %
  bool gas;              // Generalalarm Gas aktiv
  bool einbruch;         // Generalalarm Einbruch aktiv
  bool ueberfall;        // Überfallalarm aktiv
  uint32_t ueberfallId;  // laufende Nummer des Überfalls
  uint32_t ack[ANZAHL + 1];  // ack[j]: von dieser Filiale quittierte Überfall-Id der Filiale j
};

// Eingaben eines Schritts
struct Eingaben {
  uint32_t jetztMs;  // monotone Zeit (millis)
  bool gasSensor;    // MQ2 meldet Gas (bereits auf "true = Gas" umgerechnet)
  bool gasDemo;      // Demo-Taster: Gas simulieren (ohne Aufwärmsperre)
  bool bewegung;     // PIR meldet Bewegung
  bool knopf;        // Überfallknopf wurde gerade gedrückt (Flanke)
  int8_t karte;      // 0 = keine, 1..3 = Karte dieser Filiale erkannt, -1 = unbekannte Karte
  bool cloud;        // MQTT-Verbindung zu ThingsBoard steht
};

struct Ausgaben {
  Stufe stufe;
  bool allesVoll;    // alle Filialen über 70 % -> keine kann Geld abgeben
  bool tuerAuf;
  bool fensterAuf;
  bool luefter;
  bool pirScharf;
  bool gasJetzt;     // Gas gerade messbar
  Ton ton;
  Licht licht;
  char zeile1[17];
  char zeile2[17];
};

// Alles, was einen Neustart überleben muss (wird im NVS gespeichert).
struct Persist {
  uint32_t magic;
  uint8_t geld;
  bool gas;
  bool einbruch;
  bool ueberfall;
  uint32_t ueberfallId;
  uint32_t naechsteId;
  uint32_t ack[ANZAHL + 1];
  Filiale andere[ANZAHL + 1];  // zuletzt bekannte Zustände der anderen
};

struct Konfig {
  uint32_t aufwaermMs = 20000;     // MQ2 aufwärmen, Sensor in dieser Zeit ignorieren
  uint32_t gasFreiMs = 10000;      // so lange kein Gas, bevor die Karte den Gasalarm beenden darf
  uint32_t pirSperreMs = 30000;    // nach Quittieren eines Einbruchs PIR so lange ignorieren
  uint32_t pirAufwaermMs = 30000;  // PIR nach dem Einschalten ignorieren (liefert anfangs HIGH)
  uint32_t piepMs = 150;           // kurzer Warnpiepser
  uint8_t grenzeMittel = 30;       // ab 30 % mittlere Stufe
  uint8_t grenzeHoch = 70;         // über 70 % höchste Stufe ("voll")
};

class BankCore {
 public:
  explicit BankCore(uint8_t nr, const Konfig& k = Konfig());

  uint8_t nr() const { return nr_; }

  // --- Nachrichten aus ThingsBoard ---
  void setFiliale(uint8_t n, const Filiale& f);  // Shared Attribute bN
  void setOnline(uint8_t n, bool online);         // Shared Attribute onN
  void setAlleHoechste(bool an) { alleHoechste_ = an; }
  void setFreigabe(bool an) { freigabe_ = an; }   // Ersatzfreigabe der Zentrale
  void setGeld(uint8_t prozent);                  // Shared Attribute geld (Dashboard)

  // --- ein Logikschritt (in jeder loop()-Runde aufrufen) ---
  void schritt(const Eingaben& e);

  const Ausgaben& aus() const { return aus_; }
  Filiale eigene() const;            // eigener Zustand für die Telemetrie
  const Filiale& andere(uint8_t n) const { return andere_[n]; }
  bool alleHoechste() const { return alleHoechste_; }
  bool freigabe() const { return freigabe_; }

  // true, wenn sich der verteilte Zustand geändert hat (sofort senden + speichern). Setzt zurück.
  bool geaendertAbholen();
  // Letztes Ereignis als Text für das Protokoll ("" wenn keines). Setzt zurück.
  const char* ereignisAbholen();

  Persist sichern() const;
  bool laden(const Persist& p);  // false, wenn ungültig

  static constexpr uint32_t MAGIC = 0xBA4C0002;

 private:
  void meldung(const char* text);
  Stufe stufeBerechnen(bool cloud, bool& allesVoll) const;
  void karteVerarbeiten(int8_t karte, uint32_t jetzt, bool gasJetzt);
  void ueberfallPruefen();
  void anzeige(const Eingaben& e, bool gasJetzt);

  uint8_t nr_;
  Konfig k_;
  Filiale andere_[ANZAHL + 1];
  bool alleHoechste_ = false;
  bool freigabe_ = false;

  // eigener Zustand
  uint8_t geld_ = 0;
  bool gas_ = false, einbruch_ = false, ueberfall_ = false;
  uint32_t ueberfallId_ = 0, naechsteId_ = 1;
  uint32_t ack_[ANZAHL + 1] = {0, 0, 0, 0};

  // flüchtig
  bool erster_ = true;
  uint32_t startMs_ = 0;
  uint32_t letztesGasMs_ = 0;
  bool pirSperre_ = false;
  uint32_t pirSperreSeit_ = 0;
  bool piepAktiv_ = false;
  uint32_t piepSeit_ = 0;
  bool warAlarmAndere_[ANZAHL + 1] = {false, false, false, false};
  char hinweis_[17] = "";
  bool hinweisAktiv_ = false;
  uint32_t hinweisSeit_ = 0;
  bool geaendert_ = true;
  char ereignis_[64] = "";
  Ausgaben aus_{};
};

const char* stufeName(Stufe s);

}  // namespace bank
