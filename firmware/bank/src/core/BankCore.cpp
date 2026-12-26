#include "BankCore.h"

#include <stdio.h>
#include <string.h>

namespace bank {

const char* stufeName(Stufe s) {
  switch (s) {
    case NIEDRIG: return "NIEDRIG";
    case MITTEL: return "MITTEL";
    default: return "HOECHSTE";
  }
}

static bool abgelaufen(uint32_t jetzt, uint32_t seit, uint32_t dauer) {
  return (uint32_t)(jetzt - seit) >= dauer;  // überlaufsicher
}

BankCore::BankCore(uint8_t nr, const Konfig& k) : nr_(nr), k_(k) {
  memset(andere_, 0, sizeof(andere_));
}

void BankCore::meldung(const char* text) {
  strncpy(ereignis_, text, sizeof(ereignis_) - 1);
  ereignis_[sizeof(ereignis_) - 1] = 0;
}

const char* BankCore::ereignisAbholen() {
  static char kopie[64];
  strncpy(kopie, ereignis_, sizeof(kopie));
  ereignis_[0] = 0;
  return kopie;
}

bool BankCore::geaendertAbholen() {
  bool g = geaendert_;
  geaendert_ = false;
  return g;
}

void BankCore::setFiliale(uint8_t n, const Filiale& f) {
  if (n < 1 || n > ANZAHL) return;
  if (n == nr_) {
    // Eigener Zustand ist lokal maßgeblich. Nur die Nummerierung absichern, falls der
    // Speicher gelöscht wurde: neue Überfall-Ids müssen größer als alle bisherigen sein.
    if (f.ueberfallId >= naechsteId_) naechsteId_ = f.ueberfallId + 1;
    return;
  }
  bool online = andere_[n].online;
  andere_[n] = f;
  andere_[n].bekannt = true;
  andere_[n].online = online;
}

void BankCore::setOnline(uint8_t n, bool online) {
  if (n < 1 || n > ANZAHL || n == nr_) return;
  andere_[n].online = online;
}

void BankCore::setGeld(uint8_t prozent) {
  if (prozent > 100) prozent = 100;
  if (prozent != geld_) {
    geld_ = prozent;
    geaendert_ = true;
  }
}

Filiale BankCore::eigene() const {
  Filiale f{};
  f.bekannt = true;
  f.online = true;
  f.geld = geld_;
  f.gas = gas_;
  f.einbruch = einbruch_;
  f.ueberfall = ueberfall_;
  f.ueberfallId = ueberfallId_;
  for (uint8_t j = 0; j <= ANZAHL; j++) f.ack[j] = ack_[j];
  return f;
}

Stufe BankCore::stufeBerechnen(bool cloud, bool& allesVoll) const {
  allesVoll = geld_ > k_.grenzeHoch;
  bool andereOffline = false;
  for (uint8_t j = 1; j <= ANZAHL; j++) {
    if (j == nr_) continue;
    if (!andere_[j].bekannt || andere_[j].geld <= k_.grenzeHoch) allesVoll = false;
    if (!andere_[j].online) andereOffline = true;
  }
  if (geld_ > k_.grenzeHoch || allesVoll || alleHoechste_ || !cloud || andereOffline) return HOECHSTE;
  if (geld_ >= k_.grenzeMittel) return MITTEL;
  return NIEDRIG;
}

void BankCore::karteVerarbeiten(int8_t karte, uint32_t jetzt, bool gasJetzt) {
  char t[17];
  if (karte < 0) {
    strcpy(hinweis_, "Karte unbekannt");
    meldung("RFID: unbekannte Karte");
  } else if (karte != nr_) {
    snprintf(t, sizeof(t), "Karte F%u fremd", (unsigned)karte);
    strcpy(hinweis_, t);
    meldung("RFID: Karte einer anderen Filiale, ignoriert");
  } else {
    bool etwas = false;
    if (einbruch_) {
      einbruch_ = false;
      pirSperreSeit_ = jetzt;
      pirSperre_ = true;
      etwas = true;
      geaendert_ = true;
      meldung("RFID: Einbruch quittiert");
    }
    if (gas_) {
      if (!gasJetzt && abgelaufen(jetzt, letztesGasMs_, k_.gasFreiMs)) {
        gas_ = false;
        geaendert_ = true;
        meldung("RFID: Gasalarm beendet");
      } else {
        strcpy(hinweis_, gasJetzt ? "Gas noch messbar" : "Warte gasfrei");
        meldung("RFID: Gasalarm kann noch nicht beendet werden");
      }
      etwas = true;
    }
    for (uint8_t j = 1; j <= ANZAHL; j++) {
      if (j == nr_) continue;
      const Filiale& f = andere_[j];
      if (f.ueberfall && ack_[j] != f.ueberfallId) {
        ack_[j] = f.ueberfallId;
        etwas = true;
        geaendert_ = true;
        snprintf(ereignis_, sizeof(ereignis_), "RFID: Ueberfall F%u quittiert", (unsigned)j);
        strcpy(hinweis_, "Quittiert");
      }
    }
    if (!etwas) {
      strcpy(hinweis_, "Nichts zu tun");
      meldung("RFID: eigene Karte, kein Alarm offen");
    }
  }
  hinweisSeit_ = jetzt;
  hinweisAktiv_ = true;
}

void BankCore::ueberfallPruefen() {
  if (!ueberfall_) return;
  for (uint8_t j = 1; j <= ANZAHL; j++) {
    if (j == nr_) continue;
    const Filiale& f = andere_[j];
    bool quittiert = f.bekannt && f.ack[nr_] == ueberfallId_;
    bool ersatz = !f.online && freigabe_;  // ausgefallene Filiale durch Zentrale ersetzt
    if (!quittiert && !ersatz) return;
  }
  ueberfall_ = false;
  geaendert_ = true;
  meldung("Ueberfall beendet (alle Bestaetigungen da)");
}

void BankCore::schritt(const Eingaben& e) {
  const uint32_t jetzt = e.jetztMs;
  if (erster_) {
    startMs_ = jetzt;
    letztesGasMs_ = jetzt;  // nach Neustart erst wieder 10 s gasfrei abwarten
    erster_ = false;
  }

  // 1) Gas: immer lokal, Vorrang vor allem
  const bool aufgewaermt = abgelaufen(jetzt, startMs_, k_.aufwaermMs);
  const bool gasJetzt = (aufgewaermt && e.gasSensor) || e.gasDemo;
  if (gasJetzt) {
    letztesGasMs_ = jetzt;
    if (!gas_) {
      gas_ = true;
      geaendert_ = true;
      meldung("GASALARM ausgeloest");
    }
  }

  // 2) Sicherheitsstufe
  bool allesVoll = false;
  const Stufe stufe = stufeBerechnen(e.cloud, allesVoll);
  if (stufe != aus_.stufe) geaendert_ = true;

  // 3) Einbruch: nur bei höchster Stufe ist der Bewegungsmelder scharf
  if (pirSperre_ && abgelaufen(jetzt, pirSperreSeit_, k_.pirSperreMs)) pirSperre_ = false;
  const bool pirScharf = (stufe == HOECHSTE);
  const bool pirBereit = abgelaufen(jetzt, startMs_, k_.pirAufwaermMs);
  if (pirScharf && pirBereit && e.bewegung && !einbruch_ && !pirSperre_) {
    einbruch_ = true;
    geaendert_ = true;
    meldung("EINBRUCH ausgeloest");
  }

  // 4) Überfall (stiller Alarm)
  if (e.knopf && !ueberfall_) {
    uint32_t id = naechsteId_;
    for (uint8_t j = 1; j <= ANZAHL; j++)
      if (j != nr_ && andere_[j].ack[nr_] >= id) id = andere_[j].ack[nr_] + 1;
    ueberfall_ = true;
    ueberfallId_ = id;
    naechsteId_ = id + 1;
    geaendert_ = true;
    meldung("UEBERFALL ausgeloest (still)");
  }

  // 5) RFID
  if (e.karte != 0) karteVerarbeiten(e.karte, jetzt, gasJetzt);

  // 6) Überfall beenden, wenn alle nötigen Bestätigungen da sind
  ueberfallPruefen();

  // 7) Warnungen aus anderen Filialen: kurzer Piepser beim Auftreten
  for (uint8_t j = 1; j <= ANZAHL; j++) {
    if (j == nr_) continue;
    bool alarm = andere_[j].gas || andere_[j].einbruch;
    if (alarm && !warAlarmAndere_[j]) {
      piepSeit_ = jetzt;
      piepAktiv_ = true;
    }
    warAlarmAndere_[j] = alarm;
  }
  if (piepAktiv_ && abgelaufen(jetzt, piepSeit_, k_.piepMs)) piepAktiv_ = false;
  if (hinweisAktiv_ && abgelaufen(jetzt, hinweisSeit_, 3000)) hinweisAktiv_ = false;

  // 8) Aktoren
  Ausgaben& a = aus_;
  a.stufe = stufe;
  a.allesVoll = allesVoll;
  a.pirScharf = pirScharf;
  a.gasJetzt = gasJetzt;
  const bool gasAktiv = gas_ || gasJetzt;
  if (gasAktiv) {  // Sicherheitsregel: bei Gas immer auf, auch bei höchster Stufe/Einbruch/offline
    a.tuerAuf = true;
    a.fensterAuf = true;
  } else if (einbruch_) {
    a.tuerAuf = false;
    a.fensterAuf = false;
  } else {
    a.tuerAuf = (stufe != HOECHSTE);
    a.fensterAuf = (stufe == NIEDRIG);
  }
  a.luefter = gasAktiv;

  bool ueberfallOffen = false;
  for (uint8_t j = 1; j <= ANZAHL; j++)
    if (j != nr_ && andere_[j].ueberfall && ack_[j] != andere_[j].ueberfallId) ueberfallOffen = true;
  bool warnung = false;
  for (uint8_t j = 1; j <= ANZAHL; j++)
    if (j != nr_ && (andere_[j].gas || andere_[j].einbruch)) warnung = true;

  if (gasAktiv) a.ton = TON_GAS;
  else if (einbruch_) a.ton = TON_EINBRUCH;
  else if (ueberfallOffen) a.ton = TON_UEBERFALL;
  else if (piepAktiv_) a.ton = TON_PIEP;
  else a.ton = TON_AUS;

  if (gasAktiv) a.licht = LICHT_GAS;
  else if (einbruch_) a.licht = LICHT_EINBRUCH;
  else if (ueberfallOffen) a.licht = LICHT_UEBERFALL;
  else if (warnung) a.licht = LICHT_WARNUNG;
  else a.licht = LICHT_NORMAL;

  anzeige(e, gasJetzt);
}

void BankCore::anzeige(const Eingaben& e, bool gasJetzt) {
  Ausgaben& a = aus_;
  char* z1 = a.zeile1;
  char* z2 = a.zeile2;
  const size_t L = sizeof(a.zeile1);
  if (gas_ || gasJetzt) {
    snprintf(z1, L, "!! GASALARM !!");
    if (gasJetzt) snprintf(z2, L, "Lueften aktiv");
    else {
      uint32_t frei = (e.jetztMs - letztesGasMs_) / 1000;
      if (frei * 1000 >= k_.gasFreiMs) snprintf(z2, L, "Karte = Ende");
      else snprintf(z2, L, "gasfrei %2lus/%lus", (unsigned long)frei,
                    (unsigned long)(k_.gasFreiMs / 1000));
    }
  } else if (einbruch_) {
    snprintf(z1, L, "!! EINBRUCH !!");
    snprintf(z2, L, "Karte vorhalten");
  } else {
    // Hinweis: eigener Überfall wird bewusst NICHT angezeigt (stiller Alarm).
    uint8_t uf = 0, ufQ = 0, warn = 0;
    for (uint8_t j = 1; j <= ANZAHL; j++) {
      if (j == nr_) continue;
      const Filiale& f = andere_[j];
      if (f.ueberfall && ack_[j] != f.ueberfallId && !uf) uf = j;
      if (f.ueberfall && ack_[j] == f.ueberfallId && !ufQ) ufQ = j;
      if ((f.gas || f.einbruch) && !warn) warn = j;
    }
    if (uf) {
      snprintf(z1, L, "UEBERFALL F%u", (unsigned)uf);
      snprintf(z2, L, "Karte vorhalten");
    } else if (ufQ) {
      snprintf(z1, L, "UEBERFALL F%u", (unsigned)ufQ);
      snprintf(z2, L, "quittiert");
    } else if (warn) {
      snprintf(z1, L, "WARNUNG F%u", (unsigned)warn);
      snprintf(z2, L, "%s", andere_[warn].gas ? "Gasangriff" : "Einbruch");
    } else {
      snprintf(z1, L, "F%u %s", (unsigned)nr_, stufeName(a.stufe));
      snprintf(z2, L, "Geld %3u%% %s", (unsigned)geld_, e.cloud ? "online" : "OFFLN");
    }
  }
  if (hinweisAktiv_) snprintf(z2, L, "%s", hinweis_);
}

Persist BankCore::sichern() const {
  Persist p{};
  p.magic = MAGIC;
  p.geld = geld_;
  p.gas = gas_;
  p.einbruch = einbruch_;
  p.ueberfall = ueberfall_;
  p.ueberfallId = ueberfallId_;
  p.naechsteId = naechsteId_;
  for (uint8_t j = 0; j <= ANZAHL; j++) {
    p.ack[j] = ack_[j];
    p.andere[j] = andere_[j];
    p.andere[j].online = false;  // nach Neustart erst durch ThingsBoard bestätigen lassen
  }
  return p;
}

bool BankCore::laden(const Persist& p) {
  if (p.magic != MAGIC) return false;
  geld_ = p.geld > 100 ? 100 : p.geld;
  gas_ = p.gas;
  einbruch_ = p.einbruch;
  ueberfall_ = p.ueberfall;
  ueberfallId_ = p.ueberfallId;
  naechsteId_ = p.naechsteId ? p.naechsteId : 1;
  for (uint8_t j = 0; j <= ANZAHL; j++) {
    ack_[j] = p.ack[j];
    andere_[j] = p.andere[j];
    andere_[j].online = false;
  }
  geaendert_ = true;
  return true;
}

}  // namespace bank
