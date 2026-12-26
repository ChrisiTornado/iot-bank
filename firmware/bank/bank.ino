// Vernetzte Bankfiliale, Keyestudio ESP32 Smart Home (KS5009)
// Eine Firmware für alle drei Filialen. Die Logik steckt in src/core/BankCore.*
// (identisch mit Simulator und Unit-Tests), hier nur Hardware, WLAN/MQTT und Speicher.
//
// Serieller Monitor 115200 Baud, Befehl "hilfe" zeigt alle Befehle.

#include <Adafruit_NeoPixel.h>
#include <ArduinoJson.h>
#include <LiquidCrystal_I2C.h>
#include <MFRC522_I2C.h>
#include <Preferences.h>
#include <PubSubClient.h>
#include <WiFi.h>
#include <Wire.h>

#if __has_include("secrets.h")
#include "secrets.h"
#else
#error "secrets.h fehlt: cp secrets.h.example secrets.h und ausfüllen"
#endif
#include "config.h"  // nach secrets.h, damit KARTE_Fx dort gesetzt werden kann
#include "src/core/BankCore.h"

using namespace bank;

// ---------- Hardware-Objekte ----------
Adafruit_NeoPixel rgb(RGB_ANZAHL, PIN_RGB, NEO_GRB + NEO_KHZ800);
LiquidCrystal_I2C lcd(LCD_ADRESSE, 16, 2);
MFRC522_I2C rfid(RFID_ADRESSE, RFID_RESET_PIN_UNBENUTZT, &Wire);
Preferences nvs;
WiFiClient netz;
PubSubClient mqtt(netz);

BankCore* core = nullptr;
uint8_t bankNr = BANK_NR_STANDARD;
const char* TOKENS[] = {"", TOKEN_BANK1, TOKEN_BANK2, TOKEN_BANK3};

// ---------- Simulierte Eingaben über den Seriellen Monitor ----------
bool simGas = false;
bool simBewegung = false;
bool simKnopf = false;
int8_t simKarte = 0;

// ---------- Hilfen ----------
struct Taster {
  uint8_t pin;
  bool stabil = false;  // true = gedrückt
  bool roh = false;
  uint32_t seit = 0;
  bool gedruecktFlanke = false;
  void lesen(uint32_t jetzt) {
    bool r = digitalRead(pin) == LOW;
    gedruecktFlanke = false;
    if (r != roh) {
      roh = r;
      seit = jetzt;
    }
    if (r != stabil && jetzt - seit >= 30) {
      stabil = r;
      if (stabil) gedruecktFlanke = true;
    }
  }
};
Taster tUeberfall{TASTER_UEBERFALL};
Taster tDemo{TASTER_GAS_DEMO};

void servoWinkel(int pin, int winkel) {
  // 50 Hz, 14 Bit: 1 ms = 0 Grad, 2 ms = 180 Grad (aus dem ursprünglichen Sketch)
  ledcWrite(pin, map(winkel, 0, 180, 819, 1638));
}

// ---------- NVS ----------
void zustandSpeichern() {
  Persist p = core->sichern();
  char key[12];
  snprintf(key, sizeof(key), "zustand%u", bankNr);
  nvs.putBytes(key, &p, sizeof(p));
}

void zustandLaden() {
  char key[12];
  snprintf(key, sizeof(key), "zustand%u", bankNr);
  Persist p;
  if (nvs.getBytesLength(key) == sizeof(p) && nvs.getBytes(key, &p, sizeof(p)) == sizeof(p) &&
      core->laden(p)) {
    Serial.printf("NVS: Zustand geladen (Gas=%d Einbruch=%d Ueberfall=%d Id=%lu Geld=%u)\n", p.gas,
                  p.einbruch, p.ueberfall, (unsigned long)p.ueberfallId, p.geld);
  } else {
    Serial.println("NVS: kein gespeicherter Zustand, Neustart mit Grundzustand");
  }
}

// ---------- MQTT ----------
const char* T_TELEMETRIE = "v1/devices/me/telemetry";
const char* T_ATTRIBUTE = "v1/devices/me/attributes";
const char* T_ANTWORT = "v1/devices/me/attributes/response/+";
const char* T_ANFRAGE = "v1/devices/me/attributes/request/1";
String offenesEreignis;

void attributeAnwenden(JsonObjectConst o) {
  char key[4] = "b0";
  for (uint8_t n = 1; n <= ANZAHL; n++) {
    key[0] = 'b';
    key[1] = '0' + n;
    key[2] = 0;
    if (o[key].is<JsonObjectConst>()) {
      JsonObjectConst b = o[key];
      Filiale f{};
      f.bekannt = true;
      f.geld = b["geld"] | 0;
      f.gas = b["gas"] | false;
      f.einbruch = b["einbruch"] | false;
      f.ueberfall = b["ueberfall"] | false;
      f.ueberfallId = b["ueberfallId"] | 0UL;
      f.ack[1] = b["ack1"] | 0UL;
      f.ack[2] = b["ack2"] | 0UL;
      f.ack[3] = b["ack3"] | 0UL;
      core->setFiliale(n, f);
    }
    char on[4] = {'o', 'n', (char)('0' + n), 0};
    if (o[on].is<bool>()) core->setOnline(n, o[on].as<bool>());
  }
  if (o["alleHoechste"].is<bool>()) core->setAlleHoechste(o["alleHoechste"].as<bool>());
  if (o["freigabe"].is<bool>()) core->setFreigabe(o["freigabe"].as<bool>());
  if (o["geld"].is<int>()) core->setGeld((uint8_t)constrain(o["geld"].as<int>(), 0, 100));
}

void mqttEmpfang(char* topic, byte* payload, unsigned int len) {
  JsonDocument doc;
  if (deserializeJson(doc, payload, len)) {
    Serial.println("MQTT: ungueltiges JSON");
    return;
  }
  if (strncmp(topic, "v1/devices/me/attributes/response/", 34) == 0) {
    attributeAnwenden(doc["shared"].as<JsonObjectConst>());
  } else {
    attributeAnwenden(doc.as<JsonObjectConst>());
  }
}

void zustandSenden() {
  if (!mqtt.connected()) return;
  const Ausgaben& a = core->aus();
  Filiale f = core->eigene();
  JsonDocument d;
  d["geld"] = f.geld;
  d["gas"] = f.gas;
  d["einbruch"] = f.einbruch;
  d["ueberfall"] = f.ueberfall;
  d["ueberfallId"] = f.ueberfallId;
  d["ack1"] = f.ack[1];
  d["ack2"] = f.ack[2];
  d["ack3"] = f.ack[3];
  d["stufe"] = (int)a.stufe;
  d["stufeText"] = stufeName(a.stufe);
  d["tuerAuf"] = a.tuerAuf;
  d["fensterAuf"] = a.fensterAuf;
  d["luefter"] = a.luefter;
  d["gasJetzt"] = a.gasJetzt;
  d["allesVoll"] = a.allesVoll;
  d["rssi"] = WiFi.RSSI();
  d["quelle"] = "esp32";
  if (offenesEreignis.length()) d["ereignis"] = offenesEreignis;
  char buf[512];
  size_t n = serializeJson(d, buf, sizeof(buf));
  if (mqtt.publish(T_TELEMETRIE, (const uint8_t*)buf, n, false)) offenesEreignis = "";
}

uint32_t letzterWlanVersuch = 0, letzterMqttVersuch = 0;
bool warVerbunden = false;

const char* wlanStatusText(wl_status_t s) {
  switch (s) {
    case WL_NO_SSID_AVAIL: return "WLAN nicht gefunden (Name falsch oder nur 5 GHz?)";
    case WL_CONNECT_FAILED: return "Verbindung fehlgeschlagen (Passwort?)";
    case WL_CONNECTION_LOST: return "Verbindung verloren";
    case WL_DISCONNECTED: return "getrennt / verbindet noch";
    case WL_IDLE_STATUS: return "wartet";
    default: return "?";
  }
}

void wlanEreignis(WiFiEvent_t ev, WiFiEventInfo_t info) {
  if (ev == ARDUINO_EVENT_WIFI_STA_DISCONNECTED) {
    uint8_t r = info.wifi_sta_disconnected.reason;
    const char* t = r == 201 ? "AP nicht gefunden (Name/2,4 GHz pruefen)"
                  : (r == 202 || r == 15 || r == 204) ? "Anmeldung abgelehnt (Passwort pruefen)"
                  : "";
    Serial.printf("WLAN: getrennt, Grund %u %s\n", r, t);
  } else if (ev == ARDUINO_EVENT_WIFI_STA_GOT_IP) {
    Serial.printf("WLAN: verbunden, IP %s, RSSI %d dBm\n", WiFi.localIP().toString().c_str(),
                  WiFi.RSSI());
  }
}

void netzwerk(uint32_t jetzt) {
  if (WiFi.status() != WL_CONNECTED) {
    if (warVerbunden) {
      Serial.println("WLAN: Verbindung verloren -> hoechste Stufe (lokal)");
      warVerbunden = false;
    }
    // Einmal starten, danach verbindet der ESP32 selbst neu (Auto-Reconnect). Nur Status melden.
    if (letzterWlanVersuch == 0) {
      Serial.printf("WLAN: verbinde mit %s ...\n", WLAN_SSID);
      WiFi.begin(WLAN_SSID, WLAN_PASSWORT);  // kehrt sofort zurück
      letzterWlanVersuch = jetzt;
    } else if (jetzt - letzterWlanVersuch >= WLAN_RETRY_MS) {
      letzterWlanVersuch = jetzt;
      wl_status_t st = WiFi.status();
      Serial.printf("WLAN: noch nicht verbunden, Status %d: %s (Befehl 'scan' hilft)\n", st,
                    wlanStatusText(st));
    }
    return;
  }
  if (!mqtt.connected()) {
    if (warVerbunden) {
      Serial.println("MQTT: Verbindung verloren -> hoechste Stufe (lokal)");
      warVerbunden = false;
    }
    if (jetzt - letzterMqttVersuch >= MQTT_RETRY_MS || letzterMqttVersuch == 0) {
      letzterMqttVersuch = jetzt;
      char id[24];
      snprintf(id, sizeof(id), "bank%u-%06lx", bankNr, (unsigned long)(ESP.getEfuseMac() & 0xFFFFFF));
      Serial.printf("MQTT: verbinde %s:%d als bank%u (IP %s) ... ", TB_HOST, TB_PORT, bankNr,
                    WiFi.localIP().toString().c_str());
      if (mqtt.connect(id, TOKENS[bankNr], nullptr)) {
        Serial.println("ok");
        mqtt.subscribe(T_ATTRIBUTE, 1);
        mqtt.subscribe(T_ANTWORT, 1);
        mqtt.publish(T_ANFRAGE,
                     "{\"sharedKeys\":\"b1,b2,b3,on1,on2,on3,alleHoechste,freigabe,geld\"}");
        warVerbunden = true;
        zustandSenden();
      } else {
        Serial.printf("fehlgeschlagen (rc=%d)\n", mqtt.state());
      }
    }
    return;
  }
  mqtt.loop();
}

// ---------- RFID ----------
uint32_t letzteRfidAbfrage = 0;
String letzteUid;
uint32_t letzteUidZeit = 0;

int8_t rfidLesen(uint32_t jetzt) {
  if (jetzt - letzteRfidAbfrage < 150) return 0;
  letzteRfidAbfrage = jetzt;
  if (!rfid.PICC_IsNewCardPresent() || !rfid.PICC_ReadCardSerial()) return 0;
  char uid[32] = "";
  for (byte i = 0; i < rfid.uid.size && i < 10; i++) {
    char t[4];
    snprintf(t, sizeof(t), i ? ":%02X" : "%02X", rfid.uid.uidByte[i]);
    strncat(uid, t, sizeof(uid) - strlen(uid) - 1);
  }
  rfid.PICC_HaltA();
  if (letzteUid == uid && jetzt - letzteUidZeit < 2000) return 0;  // nicht doppelt zählen
  letzteUid = uid;
  letzteUidZeit = jetzt;
  for (const auto& k : KARTEN) {
    if (strcasecmp(k.uid, uid) == 0) {
      Serial.printf("RFID: Karte Filiale %u (UID=%s)\n", k.filiale, uid);
      return (int8_t)k.filiale;
    }
  }
  Serial.printf("RFID: unbekannte Karte UID=%s  (in secrets.h als KARTE_Fx eintragen)\n", uid);
  return -1;
}

// ---------- Ausgaben ----------
int aktuelleFrequenz = -1;
void tonSetzen(int f) {
  if (f == aktuelleFrequenz) return;
  aktuelleFrequenz = f;
  if (f <= 0) noTone(PIN_BUZZER);
  else tone(PIN_BUZZER, f);
}

uint32_t aktuelleFarbe = 0xFFFFFFFF;
void farbe(uint32_t c) {
  if (c == aktuelleFarbe) return;
  aktuelleFarbe = c;
  for (int i = 0; i < RGB_ANZAHL; i++) rgb.setPixelColor(i, c);
  rgb.show();
}

int tuerJetzt = -1, fensterJetzt = -1;
char lcd1[17] = "", lcd2[17] = "";

void ausgabenSetzen(uint32_t jetzt, const Ausgaben& a) {
  int tuer = a.tuerAuf ? TUER_AUF : TUER_ZU;
  int fenster = a.fensterAuf ? FENSTER_AUF : FENSTER_ZU;
  if (tuer != tuerJetzt) servoWinkel(PIN_SERVO_TUER, tuerJetzt = tuer);
  if (fenster != fensterJetzt) servoWinkel(PIN_SERVO_FENSTER, fensterJetzt = fenster);
  digitalWrite(PIN_LUEFTER_A, a.luefter ? HIGH : LOW);
  digitalWrite(PIN_LUEFTER_B, LOW);

  // Töne laut Konzept
  switch (a.ton) {
    case TON_GAS: tonSetzen((jetzt / 250) % 2 ? 1200 : 800); break;      // 800/1200 Hz alle 250 ms
    case TON_EINBRUCH: tonSetzen((jetzt / 500) % 2 ? 0 : 600); break;    // 600 Hz, 500 an/500 aus
    case TON_UEBERFALL: tonSetzen((jetzt % 100) < 50 ? 2000 : 0); break;  // 2000 Hz, Piepser alle 100 ms
    case TON_PIEP: tonSetzen(2000); break;                                // ein kurzer Piepser
    default: tonSetzen(0);
  }

  bool takt250 = (jetzt / 250) % 2;
  switch (a.licht) {
    case LICHT_GAS:
      farbe(takt250 ? rgb.Color(255, 0, 0) : 0);
      digitalWrite(PIN_LED_GELB, !takt250);
      break;
    case LICHT_EINBRUCH:
      farbe((jetzt / 500) % 2 ? rgb.Color(255, 255, 255) : rgb.Color(255, 0, 0));
      digitalWrite(PIN_LED_GELB, HIGH);
      break;
    case LICHT_UEBERFALL:
      farbe(takt250 ? rgb.Color(160, 0, 255) : 0);
      digitalWrite(PIN_LED_GELB, LOW);
      break;
    case LICHT_WARNUNG:
      farbe(rgb.Color(255, 90, 0));
      digitalWrite(PIN_LED_GELB, LOW);
      break;
    default:
      digitalWrite(PIN_LED_GELB, LOW);
      if (a.stufe == NIEDRIG) farbe(rgb.Color(0, 80, 0));
      else if (a.stufe == MITTEL) farbe(rgb.Color(80, 60, 0));
      else farbe(rgb.Color(0, 0, 80));
  }

  if (strcmp(lcd1, a.zeile1) || strcmp(lcd2, a.zeile2)) {
    strcpy(lcd1, a.zeile1);
    strcpy(lcd2, a.zeile2);
    lcd.clear();
    lcd.setCursor(0, 0);
    lcd.print(lcd1);
    lcd.setCursor(0, 1);
    lcd.print(lcd2);
  }
}

// ---------- Serielle Befehle ----------
void hilfe() {
  Serial.println(F("Befehle: status | bank 1..3 | gas an|aus | bewegung | knopf | karte 1..3 |"
                   " geld 0..100 | scan | speicher loeschen | hilfe"));
}

void statusAusgeben() {
  const Ausgaben& a = core->aus();
  Filiale f = core->eigene();
  Serial.printf("[F%u] Stufe=%s Geld=%u%% Gas=%d(jetzt %d) Einbruch=%d Ueberfall=%d/%lu "
                "Tuer=%s Fenster=%s Luefter=%d PIR=%s WLAN=%s MQTT=%s | LCD '%s' '%s'\n",
                bankNr, stufeName(a.stufe), f.geld, f.gas, a.gasJetzt, f.einbruch, f.ueberfall,
                (unsigned long)f.ueberfallId, a.tuerAuf ? "auf" : "zu", a.fensterAuf ? "auf" : "zu",
                a.luefter, a.pirScharf ? "scharf" : "aus",
                WiFi.status() == WL_CONNECTED ? "ok" : "--", mqtt.connected() ? "ok" : "--",
                a.zeile1, a.zeile2);
  for (uint8_t j = 1; j <= ANZAHL; j++) {
    if (j == bankNr) continue;
    const Filiale& o = core->andere(j);
    Serial.printf("      F%u: %s %s Geld=%u Gas=%d Einbruch=%d Ueberfall=%d/%lu Quittiert=%lu\n", j,
                  o.bekannt ? "bekannt" : "unbekannt", o.online ? "online" : "OFFLINE", o.geld, o.gas,
                  o.einbruch, o.ueberfall, (unsigned long)o.ueberfallId, (unsigned long)f.ack[j]);
  }
}

const char* authText(wifi_auth_mode_t a) {
  switch (a) {
    case WIFI_AUTH_OPEN: return "offen";
    case WIFI_AUTH_WEP: return "WEP";
    case WIFI_AUTH_WPA_PSK: return "WPA";
    case WIFI_AUTH_WPA2_PSK: return "WPA2";
    case WIFI_AUTH_WPA_WPA2_PSK: return "WPA/WPA2";
    case WIFI_AUTH_WPA3_PSK: return "WPA3";
    case WIFI_AUTH_WPA2_WPA3_PSK: return "WPA2/WPA3";
    case WIFI_AUTH_WPA2_ENTERPRISE: return "WPA2-Enterprise";
    default: return "anders";
  }
}

void wlanScan() {
  // Diagnosebefehl, blockiert ca. 2-3 s (nur auf Befehl)
  Serial.println("WLAN-Scan (nur 2,4 GHz sichtbar) ...");
  bool warOnline = WiFi.status() == WL_CONNECTED;
  if (!warOnline) {  // laufenden Verbindungsversuch anhalten, sonst schlägt der Scan fehl
    WiFi.setAutoReconnect(false);
    WiFi.disconnect(false, false);
    delay(300);
  }
  int n = WiFi.scanNetworks();
  Serial.printf("  %d Netze gefunden\n", n);
  bool gefunden = false;
  for (int k = 0; k < n; k++) {
    bool meins = WiFi.SSID(k) == WLAN_SSID;
    gefunden |= meins;
    Serial.printf("  %s %-24s RSSI %4d dBm  Kanal %2d  %s\n", meins ? "->" : "  ", WiFi.SSID(k).c_str(),
                  WiFi.RSSI(k), WiFi.channel(k), authText(WiFi.encryptionType(k)));
  }
  if (!gefunden) Serial.printf("  '%s' NICHT gefunden (5-GHz-Netz? Name exakt pruefen)\n", WLAN_SSID);
  WiFi.scanDelete();
  if (!warOnline) {
    WiFi.setAutoReconnect(true);
    WiFi.begin(WLAN_SSID, WLAN_PASSWORT);
  }
}

void befehl(String z) {
  z.trim();
  z.toLowerCase();
  if (z == "hilfe" || z == "?") hilfe();
  else if (z == "status") statusAusgeben();
  else if (z == "scan") wlanScan();
  else if (z.startsWith("bank ")) {
    int n = z.substring(5).toInt();
    if (n >= 1 && n <= 3) {
      nvs.putUChar("nr", n);
      Serial.printf("Filialnummer %d gespeichert, Neustart ...\n", n);
      delay(200);  // einmalig vor dem Neustart, Ausgabe abschicken
      ESP.restart();
    }
  } else if (z == "gas an") simGas = true;
  else if (z == "gas aus") simGas = false;
  else if (z == "bewegung") simBewegung = true;
  else if (z == "knopf") simKnopf = true;
  else if (z.startsWith("karte ")) simKarte = (int8_t)z.substring(6).toInt();
  else if (z.startsWith("geld ")) core->setGeld((uint8_t)constrain(z.substring(5).toInt(), 0, 100));
  else if (z == "speicher loeschen") {
    char key[12];
    snprintf(key, sizeof(key), "zustand%u", bankNr);
    nvs.remove(key);
    Serial.println("Gespeicherter Alarmzustand geloescht, Neustart ...");
    delay(200);
    ESP.restart();
  } else if (z.length()) {
    Serial.printf("Unbekannt: '%s'\n", z.c_str());
    hilfe();
  }
}

String eingabe;
void seriellLesen() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n' || c == '\r') {
      if (eingabe.length()) befehl(eingabe);
      eingabe = "";
    } else if (eingabe.length() < 40) {
      eingabe += c;
    }
  }
}

// ---------- Setup / Loop ----------
void setup() {
  Serial.begin(115200);
  pinMode(PIN_GAS, INPUT);
  pinMode(PIN_PIR, INPUT);
  pinMode(TASTER_UEBERFALL, INPUT);
  pinMode(TASTER_GAS_DEMO, INPUT);
  pinMode(PIN_LED_GELB, OUTPUT);
  pinMode(PIN_LUEFTER_A, OUTPUT);
  pinMode(PIN_LUEFTER_B, OUTPUT);
  digitalWrite(PIN_LUEFTER_A, LOW);
  digitalWrite(PIN_LUEFTER_B, LOW);
  ledcAttach(PIN_SERVO_TUER, 50, 14);
  ledcAttach(PIN_SERVO_FENSTER, 50, 14);

  rgb.begin();
  rgb.setBrightness(80);
  lcd.init();  // ruft Wire.begin() (SDA 21, SCL 22)
  lcd.backlight();
  rfid.PCD_Init();

  nvs.begin("bank", false);
  bankNr = nvs.getUChar("nr", BANK_NR_STANDARD);
  if (bankNr < 1 || bankNr > 3) bankNr = BANK_NR_STANDARD;
  core = new BankCore(bankNr);
  zustandLaden();

  Serial.printf("\n=== Bankfiliale %u startet (Token %s) ===\n", bankNr,
                strlen(TOKENS[bankNr]) ? "gesetzt" : "FEHLT in secrets.h");
  hilfe();

  WiFi.mode(WIFI_STA);
  WiFi.onEvent(wlanEreignis);
  WiFi.setAutoReconnect(true);
  netz.setConnectionTimeout(MQTT_CONNECT_TIMEOUT_MS);
  mqtt.setServer(TB_HOST, TB_PORT);
  mqtt.setCallback(mqttEmpfang);
  mqtt.setBufferSize(1024);
  mqtt.setKeepAlive(MQTT_KEEPALIVE_S);
  mqtt.setSocketTimeout(2);
}

uint32_t letztesLebenszeichen = 0, letzteAusgabe = 0;

void loop() {
  const uint32_t jetzt = millis();
  seriellLesen();
  tUeberfall.lesen(jetzt);
  tDemo.lesen(jetzt);

  Eingaben e{};
  e.jetztMs = jetzt;
  e.gasSensor = digitalRead(PIN_GAS) == LOW || simGas;
  e.gasDemo = tDemo.stabil;
  e.bewegung = digitalRead(PIN_PIR) == HIGH || simBewegung;
  e.knopf = tUeberfall.gedruecktFlanke || simKnopf;
  int8_t karte = rfidLesen(jetzt);
  e.karte = karte ? karte : simKarte;
  e.cloud = mqtt.connected();
  simBewegung = false;
  simKnopf = false;
  simKarte = 0;

  core->schritt(e);
  ausgabenSetzen(jetzt, core->aus());

  const char* ev = core->ereignisAbholen();
  if (ev[0]) {
    Serial.printf(">>> %s\n", ev);
    offenesEreignis = ev;
  }
  if (core->geaendertAbholen()) {
    zustandSpeichern();
    zustandSenden();
    letztesLebenszeichen = jetzt;
  }
  if (jetzt - letztesLebenszeichen >= LEBENSZEICHEN_MS) {
    letztesLebenszeichen = jetzt;
    zustandSenden();
  }
  netzwerk(jetzt);

  if (jetzt - letzteAusgabe >= 5000) {
    letzteAusgabe = jetzt;
    statusAusgeben();
  }
}
