// Keyestudio ESP32 Smart Home (KS5009)
// Use Case: Gasalarm
// Gas erkannt  ->  Tür + Fenster auf, Lüfter an, rotes Blinklicht, Sirene, Display Warnung
// Kein Gas mehr -> nach Nachlaufzeit alles wieder zu und aus
//
// Bibliotheken: Adafruit NeoPixel, LiquidCrystal_I2C
// Board: ESP32 Dev Module, Upload Speed 115200, Serieller Monitor 115200

#include <Adafruit_NeoPixel.h>
#include <Wire.h>
#include <LiquidCrystal_I2C.h>

// ---------- Pins (laut Keyestudio KS5009 Doku) ----------
#define GAS           23   // Gassensor, digital: 0 = Gas erkannt
#define RGB_PIN       26   // 4 RGB LEDs
#define RGB_COUNT     4
#define LED_Y         12   // gelbe LED
#define BUZZER        25
#define FAN1          19
#define FAN2          18
#define SERVO_WINDOW  5
#define SERVO_DOOR    13
#define BTN1          16   // linker Taster = Demo Alarm (ohne echtes Gas)

// ---------- Einstellungen ----------
const int TUER_ZU   = 0;     // Winkel Tür geschlossen
const int TUER_AUF  = 180;   // Winkel Tür offen
const int FENSTER_ZU  = 0;
const int FENSTER_AUF = 180;
const unsigned long NACHLAUF_MS = 10000;  // so lange nach dem letzten Gas weiterlüften
const int AUFWAERMEN_S = 20;               // Sensor braucht etwas Zeit nach dem Einschalten

Adafruit_NeoPixel rgb(RGB_COUNT, RGB_PIN, NEO_GRB + NEO_KHZ800);
LiquidCrystal_I2C lcd(0x27, 16, 2);

bool alarmAktiv = false;
unsigned long letztesGas = 0;

// ---------- Hilfsfunktionen ----------
void servoWrite(int pin, int winkel) {
  // 50 Hz, 14 Bit: 1 ms = 0 Grad, 2 ms = 180 Grad
  ledcWrite(pin, map(winkel, 0, 180, 819, 1638));
}

void setAll(uint32_t farbe) {
  for (int i = 0; i < RGB_COUNT; i++) rgb.setPixelColor(i, farbe);
  rgb.show();
}

void lcdShow(const char* z1, const char* z2) {
  lcd.clear();
  lcd.setCursor(0, 0); lcd.print(z1);
  lcd.setCursor(0, 1); lcd.print(z2);
}

void alarmStart() {
  alarmAktiv = true;
  Serial.println(">>> GASALARM! Tuer und Fenster auf, Luefter an");
  lcdShow("!! GASALARM !!", "Lueften aktiv");
  servoWrite(SERVO_DOOR, TUER_AUF);
  servoWrite(SERVO_WINDOW, FENSTER_AUF);
  digitalWrite(FAN1, HIGH);
  digitalWrite(FAN2, LOW);
}

void alarmEnde() {
  alarmAktiv = false;
  Serial.println(">>> Entwarnung. Alles wieder zu.");
  noTone(BUZZER);
  setAll(rgb.Color(0, 80, 0));   // grün = alles ok
  digitalWrite(LED_Y, LOW);
  digitalWrite(FAN1, LOW);
  servoWrite(SERVO_DOOR, TUER_ZU);
  servoWrite(SERVO_WINDOW, FENSTER_ZU);
  lcdShow("Status: OK", "Kein Gas");
}

// ---------- Setup ----------
void setup() {
  Serial.begin(115200);

  pinMode(GAS, INPUT);
  pinMode(BTN1, INPUT);
  pinMode(LED_Y, OUTPUT);
  pinMode(FAN1, OUTPUT);
  pinMode(FAN2, OUTPUT);

  ledcAttach(SERVO_DOOR, 50, 14);
  ledcAttach(SERVO_WINDOW, 50, 14);

  rgb.begin();
  rgb.setBrightness(80);
  lcd.init();
  lcd.backlight();

  // Startzustand: alles zu
  servoWrite(SERVO_DOOR, TUER_ZU);
  servoWrite(SERVO_WINDOW, FENSTER_ZU);
  digitalWrite(FAN1, LOW);
  digitalWrite(FAN2, LOW);

  // Sensor aufwärmen lassen, sonst gibt es Fehlalarme
  for (int s = AUFWAERMEN_S; s > 0; s--) {
    char z2[17];
    snprintf(z2, sizeof(z2), "noch %2d s", s);
    lcdShow("Sensor waermt", z2);
    setAll(rgb.Color(0, 0, 60));   // blau = Aufwärmen
    delay(1000);
  }
  alarmEnde();   // in den Normalzustand
}

// ---------- Loop ----------
void loop() {
  bool gasErkannt  = (digitalRead(GAS) == LOW);
  bool demoGedrueckt = (digitalRead(BTN1) == LOW);

  if (gasErkannt || demoGedrueckt) {
    letztesGas = millis();
    if (!alarmAktiv) alarmStart();
  }

  if (alarmAktiv) {
    // rotes Blinklicht + gelbe LED im Wechsel
    bool an = (millis() / 250) % 2;
    setAll(an ? rgb.Color(255, 0, 0) : 0);
    digitalWrite(LED_Y, !an);

    // Sirene: Ton wechselt zwischen hoch und tief
    tone(BUZZER, an ? 1200 : 800);

    // Nachlaufzeit vorbei und kein Gas mehr -> Entwarnung
    if (millis() - letztesGas > NACHLAUF_MS) {
      alarmEnde();
    }
  }

  // Status im Seriellen Monitor (alle 500 ms)
  static unsigned long letzteAusgabe = 0;
  if (millis() - letzteAusgabe > 500) {
    Serial.printf("Gas=%s  Alarm=%s\n", gasErkannt ? "JA" : "nein", alarmAktiv ? "AN" : "aus");
    letzteAusgabe = millis();
  }

  delay(20);
}
