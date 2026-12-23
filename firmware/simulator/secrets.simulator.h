// For the online simulator only. In Wokwi, name this file secrets.h.
// Free Wokwi projects are public: never put a real key or Wi-Fi password here.
#pragma once

#define WIFI_NAME "Wokwi-GUEST"
#define WIFI_PASSWORD ""
#define SERVER_URL "https://ovitrap-twin-admihpeh5q-as.a.run.app"
#define DEVICE_KEY "paste-the-temporary-key-here"  // only in Wokwi, never in this file

#define DEVICE_ID "fake-wokwi-01"  // names starting with fake- are labelled as simulated
#define DHT_TYPE DHT22      // the simulator has no DHT11
// The trap's own limit is the real 5 days. To see it drain without a server, use:
// #define SAFETY_SECONDS 60
