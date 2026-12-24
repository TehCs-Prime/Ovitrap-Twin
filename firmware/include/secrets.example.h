// Copy this file to secrets.h and fill it in. Never commit secrets.h.
#pragma once

#define WIFI_NAME "your-wifi"
#define WIFI_PASSWORD "your-password"
#define MQTT_HOST "192.168.0.10"  // address of the computer that runs Mosquitto
#define MQTT_USER "trap"          // remove these two lines if the broker needs no password
#define MQTT_PASSWORD "same-as-in-Mosquitto"

// Only for the online simulator, which has no DHT11:
// #define DHT_TYPE DHT22

// Only for testing the self-drain. 1 second counts as 1 hour, so it takes 2 to 4 minutes.
// #define SAFETY_SPEED 3600
