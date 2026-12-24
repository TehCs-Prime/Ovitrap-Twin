// Copy this file to secrets.h and fill it in. Never commit secrets.h.
#pragma once

#define WIFI_NAME "your-wifi"
#define WIFI_PASSWORD "your-password"
#define MQTT_HOST "0.0.0.0"  // address of our broker VM, or of the computer that runs Mosquitto
#define MQTT_PORT 8883  // 8883: encrypted. 1883: not encrypted, only for Mosquitto on your own Wi-Fi
#define MQTT_USER "ovitrap"          // remove these two lines if the broker needs no password
#define MQTT_PASSWORD "same-as-in-the-broker"

// Only for the online simulator, which has no DHT11:
// #define DHT_TYPE DHT22

// Only for testing the self-drain. 1 second counts as 1 hour, so it takes 2 to 4 minutes.
// #define SAFETY_SPEED 3600
