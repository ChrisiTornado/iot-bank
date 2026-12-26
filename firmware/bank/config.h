// Konfiguration der Filiale. Eine Firmware für alle drei Häuser.
#pragma once
#include <stdint.h>

// ---------- Filialnummer ----------
// Standard beim ersten Start. Zum Testen mit nur einem Haus lässt sie sich im
// Seriellen Monitor umschalten:  bank 1  /  bank 2  /  bank 3   (wird im NVS gespeichert)
#define BANK_NR_STANDARD 3

// ---------- Pins, Quelle: offizielle Keyestudio KS5009 Doku ----------
// https://docs.keyestudio.com/projects/KS5009/en/latest/  (Arduino-Lektionen)
#define PIN_GAS          23  // MQ2 digital, LOW = Gas          (Projekt 8.2 "Dangerous Gas Alarm")
#define PIN_PIR          14  // PIR, HIGH = Bewegung           (Projekt 3.1 "Read the PIR Motion Sensor")
#define PIN_TASTER1      16  // Taster 1, LOW = gedrückt        (Projekt 2.1 "Read the Button")
#define PIN_TASTER2      27  // Taster 2, LOW = gedrückt        (Projekt 2.1 "Read the Button")
#define PIN_RGB          26  // 4 x SK6812                      (Projekt 6.1 "Control SK6812")
#define RGB_ANZAHL       4
#define PIN_LED_GELB     12  // gelbe LED                       (Projekt 13.2 "IoT Smart Home")
#define PIN_BUZZER       25  // passiver Summer                 (Projekt 8.2)
#define PIN_LUEFTER_A    19  // Lüfter INA                      (Projekt 7.1 "Control the Fan")
#define PIN_LUEFTER_B    18  // Lüfter INB                      (Projekt 7.1)
#define PIN_SERVO_FENSTER 5  // Servo Fenster                   (Projekt 5.1 "Control the Door", Tabelle)
#define PIN_SERVO_TUER   13  // Servo Tür                       (Projekt 5.1)
// I2C: SDA 21, SCL 22 (ESP32-Standard, Projekt 10 "Open the Door")
#define LCD_ADRESSE      0x27  // LCD1602                       (Projekt 10, 8.2)
#define RFID_ADRESSE     0x28  // MFRC522 über I2C              (Projekt 10: "MFRC522 mfrc522(0x28)")
// Die Bibliothek MFRC522_I2C verlangt einen Reset-Pin und schaltet ihn auf OUTPUT.
// Das KS5009-Modul hat keinen Reset am ESP32. GPIO4 ist laut Doku unbelegt (Annahme).
#define RFID_RESET_PIN_UNBENUTZT 4

// ---------- Taster-Belegung ----------
#define TASTER_UEBERFALL PIN_TASTER2  // "roter Knopf" der Überfallmeldung
#define TASTER_GAS_DEMO  PIN_TASTER1  // wie im ursprünglichen Gasalarm-Sketch: Gas simulieren

// ---------- Servo-Winkel (aus dem ursprünglichen Sketch) ----------
#define TUER_ZU      0
#define TUER_AUF     180
#define FENSTER_ZU   0
#define FENSTER_AUF  180

// ---------- Zeiten ----------
#define LEBENSZEICHEN_MS   5000   // alle 5 s Zustand an ThingsBoard
#define WLAN_RETRY_MS     30000  // neuer Versuch erst, wenn der alte sicher vorbei ist
#define MQTT_RETRY_MS      5000
#define MQTT_CONNECT_TIMEOUT_MS 1000  // TCP-Verbindungsaufbau, kurz halten (Hauptschleife)
#define MQTT_KEEPALIVE_S     10

// ---------- RFID-Karten ----------
// UIDs auslesen: Karte an den Leser halten, der Serielle Monitor zeigt
//   "RFID: unbekannte Karte UID=XX:XX:XX:XX"
// Die UID gehört in secrets.h (nicht eingecheckt, persönliche Karten), z. B.:
//   #define KARTE_F3 "04:AA:BB:CC:DD:EE:FF"
// Jede Filiale muss alle drei UIDs kennen. Ohne Karte: im Seriellen Monitor "karte 3".
#ifndef KARTE_F1
#define KARTE_F1 "00:00:00:01"  // Platzhalter
#endif
#ifndef KARTE_F2
#define KARTE_F2 "00:00:00:02"  // Platzhalter
#endif
#ifndef KARTE_F3
#define KARTE_F3 "00:00:00:03"  // Platzhalter
#endif
struct KarteZuordnung {
  uint8_t filiale;
  const char* uid;
};
static const KarteZuordnung KARTEN[] = {
    {1, KARTE_F1},  // Filiale 1 (Michael)
    {2, KARTE_F2},  // Filiale 2 (Benjamin)
    {3, KARTE_F3},  // Filiale 3 (Christophe)
};
