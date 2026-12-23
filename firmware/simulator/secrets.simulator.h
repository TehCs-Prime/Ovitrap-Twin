// For the online simulator only. In Wokwi, name this file secrets.h.
// Free Wokwi projects are public: never put a real key or Wi-Fi password here.
#pragma once

#define WIFI_NAME "Wokwi-GUEST"
#define WIFI_PASSWORD ""
#define SERVER_URL "http://no-server-yet.invalid"  // until the server is on Google Cloud
#define DEVICE_KEY "simulator-only"

#define DHT_TYPE DHT22      // the simulator has no DHT11
#define SAFETY_SECONDS 60   // 60 seconds instead of 5 days, to see the self-drain
