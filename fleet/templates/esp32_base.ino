// fleet/templates/esp32_base.ino

#include <WiFi.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>

// These tags will be auto-replaced by Django!
const char* ssid = "{{ WIFI_SSID }}";
const char* password = "{{ WIFI_PASSWORD }}";
const char* serverUrl = "http://{{ SERVER_IP }}:8000/api/v1/hardware/{{ DEVICE_ID }}/status/";
const int RELAY_PIN = 4; 

void setup() {
  Serial.begin(115200);
  pinMode(RELAY_PIN, OUTPUT);
  digitalWrite(RELAY_PIN, LOW);

  Serial.print("Connecting to WiFi");
  WiFi.begin(ssid, password);
  while (WiFi.status() != WL_CONNECTED) {
    delay(1000);
    Serial.print(".");
  }
  Serial.println("\nConnected!");
}

void loop() {
  if (WiFi.status() == WL_CONNECTED) {
    HTTPClient http;
    http.begin(serverUrl);
    int httpResponseCode = http.GET();

    if (httpResponseCode == 200) {
      String payload = http.getString();
      StaticJsonDocument<200> doc;
      deserializeJson(doc, payload);
      
      bool isTurnedOn = doc["pin_state"];
      if (isTurnedOn) {
        digitalWrite(RELAY_PIN, HIGH);
      } else {
        digitalWrite(RELAY_PIN, LOW);
      }
    }
    http.end();
  }
  delay(2000);
}