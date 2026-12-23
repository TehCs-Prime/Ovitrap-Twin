// Ovitrap Twin: the trap. Reads the sensors, reports every few seconds, does what the server
// asks, and drains by itself after 5 days even without internet.
#include <Arduino.h>
#include <ArduinoJson.h>
#include <DHT.h>
#include <DallasTemperature.h>
#include <ESP32Servo.h>
#include <HTTPClient.h>
#include <OneWire.h>
#include <Preferences.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <time.h>

#include "google_roots.h"
#include "rules.h"
#include "secrets.h"

#ifndef DHT_TYPE
#define DHT_TYPE DHT11
#endif
#ifndef DEVICE_ID
#define DEVICE_ID "trap-01"
#endif
#ifndef SAFETY_SECONDS
#define SAFETY_SECONDS (5UL * 24 * 3600)
#endif

const int WATER_PROBE = 4, DHT_PIN = 27, LEVEL_SIGNAL = 34, LEVEL_POWER = 25, SERVO = 13;
const int RED = 18, BLUE = 19, GREEN = 21;

// Set these three on the real trap (IMPLEMENTATION.md, section 13).
const float DRY_BELOW = 500;  // keep the same as LEVEL_DRY_BELOW on the server
const int TUBE_UP = 0, TUBE_DOWN = 90;  // servo degrees

const uint16_t SERVER_WAIT = 15000;  // ms. A new https connection or a sleeping server is slow
const uint32_t SAVE_EVERY = 600;  // seconds. Saving too often would wear out the memory

OneWire wire(WATER_PROBE);
DallasTemperature probe(&wire);
DHT dht(DHT_PIN, DHT_TYPE);
Servo tube;
Preferences memory;
Trap trap;
WiFiClient plain;
WiFiClientSecure secure;
HTTPClient http;  // kept open between reports, because a new https connection is slow

std::vector<float> waterTemp, airTemp, humidity, level;
String led = "off", lastCommand;
uint32_t messageNumber = 0, intervalSeconds = 5;
uint32_t lastTick = 0, lastDht = 0, lastSent = 0, lastSaved = 0;
time_t savedTime = 0;     // server time at the last save, from before the restart
time_t serverTime = 0;    // the newest server time, and when we got it
uint32_t serverTimeAt = 0;

void remember(std::vector<float>& samples, float value, size_t keep) {
    samples.push_back(value);
    if (samples.size() > keep) samples.erase(samples.begin());
}

void setLed(const String& colour) {
    led = colour;
    digitalWrite(RED, colour == "red");
    digitalWrite(BLUE, colour == "blue");
    digitalWrite(GREEN, colour == "green");
}

void saveTrap() {
    memory.putUChar("drain", (uint8_t)trap.drain);
    memory.putBool("filled", trap.filled);
    memory.putUInt("seconds", trap.secondsFilled);
    if (serverTime) memory.putLong64("time", serverTime + (millis() - serverTimeAt) / 1000);
    lastSaved = millis();
}

void moveTube() {
    tube.write(trap.drain == Drain::CLOSED ? TUBE_UP : TUBE_DOWN);
    saveTrap();
}

void readLevel() {
    digitalWrite(LEVEL_POWER, HIGH);  // on only while reading, to slow corrosion
    delay(10);
    level.clear();
    for (int i = 0; i < 5; i++) level.push_back(analogRead(LEVEL_SIGNAL));
    digitalWrite(LEVEL_POWER, LOW);
}

void addSensor(JsonDocument& message, const char* name, const std::vector<float>& samples,
               Limits limits, bool isWaterProbe = false) {
    JsonArray raw = message["raw"][name].to<JsonArray>();
    for (float value : samples) {
        if (std::isnan(value)) raw.add(nullptr);
        else raw.add(value);
    }
    float value = clean(samples, limits, isWaterProbe);
    if (std::isnan(value)) message["clean"][name] = nullptr;
    else message["clean"][name] = value;
}

String buildMessage() {
    JsonDocument message;
    message["device_id"] = DEVICE_ID;
    message["seq"] = ++messageNumber;
    message["uptime_ms"] = millis();
    addSensor(message, "water_temp_c", waterTemp, WATER_TEMP, true);
    addSensor(message, "air_temp_c", airTemp, AIR_TEMP);
    addSensor(message, "humidity_pct", humidity, HUMIDITY);
    addSensor(message, "water_level_adc", level, WATER_LEVEL);
    const char* names[] = {"closed", "draining", "open"};
    message["drain_state"] = names[(int)trap.drain];
    message["led"] = led;
    if (lastCommand.isEmpty()) message["last_command_id"] = nullptr;
    else message["last_command_id"] = lastCommand;
    String text;
    serializeJson(message, text);
    return text;
}

void runCommands(JsonArray commands) {
    // Commands come in order, so everything up to the last one we did is already done.
    bool skipping = false;
    for (JsonObject command : commands) skipping |= lastCommand == command["id"].as<const char*>();
    for (JsonObject command : commands) {
        String id = command["id"], type = command["type"];
        if (skipping) {
            skipping = id != lastCommand;
            continue;
        }
        if (type == "SET_LED") setLed(command["value"].as<String>());
        if (type == "DRAIN") trap.startDrain();
        if (type == "CLOSE_DRAIN") trap.closeDrain();
        if (type != "SET_LED") moveTube();
        lastCommand = id;
        Serial.printf("Did %s %s\n", id.c_str(), type.c_str());
    }
}

void learnTime(const char* text) {
    // Like 2026-12-28T10:00:05+08:00. The zone never changes, so differences are right.
    struct tm parts = {};
    if (!text || !strptime(text, "%Y-%m-%dT%H:%M:%S", &parts)) return;
    serverTime = mktime(&parts);
    serverTimeAt = millis();
    if (savedTime) {  // first answer after a restart: count the time we were switched off
        int64_t off = (int64_t)serverTime - savedTime - millis() / 1000;
        if (off > 0) trap.addTimeOff(off);
        savedTime = 0;
        saveTrap();
    }
}

void printStatus() {
    const char* names[] = {"closed", "draining", "open"};
    Serial.printf("Water %.1f C | air %.1f C | humidity %.0f%% | level %.0f | drain %s | LED %s | "
                  "filled for %lu s\n",
                  clean(waterTemp, WATER_TEMP, true), clean(airTemp, AIR_TEMP),
                  clean(humidity, HUMIDITY), clean(level, WATER_LEVEL), names[(int)trap.drain],
                  led.c_str(), (unsigned long)trap.secondsFilled);
}

void send() {
    printStatus();
    String message = buildMessage();
    if (WiFi.status() != WL_CONNECTED) {
        Serial.println("No Wi-Fi");
        return;
    }
    http.setReuse(true);
    http.setConnectTimeout(SERVER_WAIT);
    http.setTimeout(SERVER_WAIT);
    String address = String(SERVER_URL) + "/api/v1/readings";
    if (address.startsWith("https")) http.begin(secure, address);
    else http.begin(plain, address);
    http.addHeader("Content-Type", "application/json");
    http.addHeader("X-Device-Key", DEVICE_KEY);
    int code = http.POST(message);
    JsonDocument reply;
    if (code == 200 && !deserializeJson(reply, http.getString())) {
        learnTime(reply["server_time"]);
        intervalSeconds = std::max(1, reply["interval_s"] | 5);
        runCommands(reply["commands"].as<JsonArray>());
        Serial.printf("Sent #%lu\n", (unsigned long)messageNumber);
    } else if (code == 200) {
        Serial.println("The server's reply could not be read");
    } else {
        char reason[100] = "";
        if (address.startsWith("https")) secure.lastError(reason, sizeof(reason));
        Serial.printf("Server problem: %d %s %s\n  address: %s\n", code,
                      HTTPClient::errorToString(code).c_str(), reason, address.c_str());
    }
    http.end();
}

void setup() {
    Serial.begin(115200);
    for (int pin : {RED, BLUE, GREEN, LEVEL_POWER}) pinMode(pin, OUTPUT);
    setLed("off");

    memory.begin("trap");
    trap.drain = (Drain)memory.getUChar("drain", 0);
    trap.filled = memory.getBool("filled", false);
    trap.secondsFilled = memory.getUInt("seconds", 0);
    savedTime = memory.getLong64("time", 0);

    tube.attach(SERVO);
    tube.write(trap.drain == Drain::CLOSED ? TUBE_UP : TUBE_DOWN);

    dht.begin();
    probe.begin();
    probe.setWaitForConversion(false);  // measure in the background
    probe.requestTemperatures();

    secure.setCACert(GOOGLE_ROOTS);
    WiFi.mode(WIFI_STA);
    WiFi.setAutoReconnect(true);
    WiFi.begin(WIFI_NAME, WIFI_PASSWORD);
    lastTick = millis();
}

void loop() {
    uint32_t now = millis();
    // The DHT11 needs about 2 seconds between readings, so keep its last 3.
    if (now - lastDht >= 2100) {
        lastDht = now;
        dht.read(true);
        remember(airTemp, dht.readTemperature(), 3);
        remember(humidity, dht.readHumidity(), 3);
    }
    // `while`, so seconds spent waiting for the server still count towards the 5 days.
    bool ticked = now - lastTick >= 1000;
    if (ticked) {
        remember(waterTemp, probe.getTempCByIndex(0), 5);
        probe.requestTemperatures();
        readLevel();
    }
    while (now - lastTick >= 1000) {
        lastTick += 1000;
        if (trap.everySecond(clean(level, WATER_LEVEL), DRY_BELOW, SAFETY_SECONDS)) {
            // The trap changed by itself, so set its light too. The server corrects it if needed.
            setLed(trap.drain == Drain::DRAINING ? "blue" : "red");
            Serial.println(trap.drain == Drain::DRAINING ? "5-day limit reached: draining by itself"
                                                         : "The trap is empty");
            moveTube();
        }
    }
    if (now - lastSaved >= SAVE_EVERY * 1000) saveTrap();
    if (now - lastSent >= intervalSeconds * 1000 && waterTemp.size() == 5 && airTemp.size() == 3) {
        lastSent = now;
        send();
    }
}
