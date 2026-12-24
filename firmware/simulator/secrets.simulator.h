// For the online simulator only. In Wokwi, name this file secrets.h.
// Free Wokwi projects are public: never put a real key or Wi-Fi password here.
#pragma once

#define WIFI_NAME "Wokwi-GUEST"
#define WIFI_PASSWORD ""
// Wokwi runs on the internet, so it cannot reach a broker on the laptop. Use the online broker.
#define MQTT_HOST "address-of-the-online-broker"
#define MQTT_USER "simulator"
#define MQTT_PASSWORD "paste-the-temporary-password-here"  // only in Wokwi, never in this file

#define DEVICE_ID "fake-wokwi-01"  // names starting with fake- are labelled as simulated
#define DHT_TYPE DHT22      // the simulator has no DHT11
// The trap's own limit runs in real days. To see it drain without a server, use:
// #define SAFETY_SPEED 3600
