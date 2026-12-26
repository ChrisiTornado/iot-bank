// Diagnose: zeigt alle 2,4-GHz-Netze, die der ESP32 sieht (ohne Verbindungsversuch).
// Flashen: arduino-cli compile --profile ks5009 firmware/wlan_scan && arduino-cli upload --profile ks5009 -p <PORT> firmware/wlan_scan
#include <WiFi.h>
void setup() {
  Serial.begin(115200);
  WiFi.mode(WIFI_STA);
  WiFi.disconnect();
}
void loop() {
  int n = WiFi.scanNetworks();
  Serial.printf("--- %d Netze ---\n", n);
  for (int i = 0; i < n; i++)
    Serial.printf("%-32s RSSI %4d  Kanal %2d  Verschl. %d\n", WiFi.SSID(i).c_str(), WiFi.RSSI(i),
                  WiFi.channel(i), WiFi.encryptionType(i));
  for (int i = 0; i < n; i++) {  // Namen Byte für Byte, um z. B. ’ statt ' zu erkennen
    String s = WiFi.SSID(i);
    if (s.indexOf("hristoph") < 0 && s.indexOf("Phone") < 0 && s.indexOf("phone") < 0) continue;
    Serial.printf("HEX \"%s\": ", s.c_str());
    for (size_t k = 0; k < s.length(); k++) Serial.printf("%02X ", (uint8_t)s[k]);
    Serial.println();
  }
  WiFi.scanDelete();
  delay(5000);
}
