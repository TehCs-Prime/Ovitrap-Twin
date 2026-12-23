// Copy this file to secrets.h and fill it in. Never commit secrets.h.
#pragma once

#define WIFI_NAME "your-wifi"
#define WIFI_PASSWORD "your-password"
#define SERVER_URL "http://192.168.0.10:8000"  // no / at the end
#define DEVICE_KEY "same-as-in-.env"

// Only for the online simulator, which has no DHT11:
// #define DHT_TYPE DHT22

// Only for testing the self-drain. Without this line it is 5 days.
// #define SAFETY_SECONDS 60
