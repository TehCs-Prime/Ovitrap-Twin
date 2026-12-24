// Ovitrap Twin: the trap. Reads the sensors, reports to the server, does what the server
// asks, and drains by itself 1 day before the first pupa, even without internet.
#include <Arduino.h>
#include <ArduinoJson.h>
#include <DHT.h>
#include <DallasTemperature.h>
#include <ESP32Servo.h>
#include <OneWire.h>
#include <Preferences.h>
#include <PubSubClient.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <time.h>

#include "broker_ca.h"
#include "rules.h"
#include "secrets.h"

#ifndef DHT_TYPE
#define DHT_TYPE DHT11
#endif
#ifndef DEVICE_ID
#define DEVICE_ID "trap-01"
#endif
#ifndef MQTT_PORT
#define MQTT_PORT 1883
#endif
#ifndef SAFETY_SPEED
#define SAFETY_SPEED 1  // normal time
#endif

const int WATER_PROBE = 4, DHT_PIN = 27, LEVEL_SIGNAL = 34, LEVEL_POWER = 25, SERVO = 13;
const int RED = 18, BLUE = 19, GREEN = 21;

// Set these three on the real trap (IMPLEMENTATION.md, section 13).
const float DRY_BELOW = 500;  // keep the same as LEVEL_DRY_BELOW on the server
const int TUBE_UP = 0, TUBE_DOWN = 90;  // servo degrees

const char* READINGS = "ovitrap/" DEVICE_ID "/readings";  // the trap sends here
const char* COMMANDS = "ovitrap/" DEVICE_ID "/commands";  // the server answers here
const uint16_t MESSAGE_SIZE = 2048;  // bytes. A reading is about 500, an answer usually less
const uint32_t SAVE_EVERY = 600;  // seconds. Saving too often would wear out the memory

OneWire wire(WATER_PROBE);
DallasTemperature probe(&wire);
DHT dht(DHT_PIN, DHT_TYPE);
Servo tube;
Preferences memory;
Trap trap;
#if MQTT_PORT == 8883
WiFiClientSecure network;  // encrypted
#else
WiFiClient network;
#endif
PubSubClient broker(network);

std::vector<float> waterTemp, airTemp, humidity, level;
String led = "off";
DoneCommands done;
uint32_t messageNumber = 0, intervalSeconds = 5;
uint32_t lastTick = 0, lastDht = 0, lastSent = 0, lastTry = 0, lastSaved = 0;
bool news = false;  // the trap filled, drained or emptied by itself: tell the server now
time_t savedTime = 0;     // server time at the last save, from before the restart
time_t serverTime = 0;    // the newest server time, and when we got it
uint32_t serverTimeAt = 0;
uint32_t lastAnswer = 0;  // when the server last answered. 0 = never

void setLed(const String& colour) {
    led = colour;
    digitalWrite(RED, colour == "red");
    digitalWrite(BLUE, colour == "blue");
    digitalWrite(GREEN, colour == "green");
}

void saveTrap() {
    memory.putUChar("drain", (uint8_t)trap.drain);
    memory.putBool("filled", trap.filled);
    memory.putDouble("grown", trap.grown);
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
    if (done.last().empty()) message["last_command_id"] = nullptr;
    else message["last_command_id"] = done.last();
    String text;
    serializeJson(message, text);
    return text;
}

void runCommands(JsonArray commands) {
    for (JsonObject command : commands) {
        String id = command["id"], type = command["type"];
        if (!done.isNew(id.c_str())) continue;  // the server repeats commands until we report them
        if (type == "SET_LED") setLed(command["value"].as<String>());
        if (type == "DRAIN") trap.startDrain();
        if (type == "CLOSE_DRAIN") trap.closeDrain();
        if (type != "SET_LED") moveTube();
        done.add(id.c_str());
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
                  "growth %.3f, drains by itself in %.1f days\n",
                  clean(waterTemp, WATER_TEMP, true), clean(airTemp, AIR_TEMP),
                  clean(humidity, HUMIDITY), clean(level, WATER_LEVEL), names[(int)trap.drain],
                  led.c_str(), trap.grown,
                  trap.filled && trap.drain == Drain::CLOSED ? trap.daysLeft() : NAN);
    if (lastAnswer) Serial.printf("Last answer from the server: %lu s ago\n",
                                  (unsigned long)(millis() - lastAnswer) / 1000);
    else Serial.println("No answer from the server yet");
}

// The server answers every reading, and also sends Allow the moment staff press it.
void onAnswer(char* topic, uint8_t* bytes, unsigned int length) {
    JsonDocument answer;
    if (deserializeJson(answer, bytes, length)) {
        Serial.println("The server's answer could not be read");
        return;
    }
    lastAnswer = millis();
    learnTime(answer["server_time"]);
    intervalSeconds = std::max(1, answer["interval_s"] | 5);
    runCommands(answer["commands"].as<JsonArray>());
}

bool connectBroker() {
    if (broker.connected()) return true;
#ifdef MQTT_USER
    bool ok = broker.connect(DEVICE_ID, MQTT_USER, MQTT_PASSWORD);
#else
    bool ok = broker.connect(DEVICE_ID);
#endif
    if (ok) {
        broker.subscribe(COMMANDS, 1);
        Serial.println("Connected to the broker");
    } else {
        // -2: not reachable, check MQTT_HOST. 4 or 5: wrong user name or password.
        Serial.printf("Broker problem %d at %s:%d\n", broker.state(), MQTT_HOST, MQTT_PORT);
    }
    return ok;
}

bool send() {
    printStatus();
    if (WiFi.status() != WL_CONNECTED) {
        Serial.println("No Wi-Fi");
        return false;
    }
    if (!connectBroker()) return false;
    String message = buildMessage();
    bool ok = broker.publish(READINGS, message.c_str());
    if (ok) Serial.printf("Sent #%lu\n", (unsigned long)messageNumber);
    else Serial.println("The reading could not be sent");
    return ok;
}

void setup() {
    Serial.begin(115200);
    for (int pin : {RED, BLUE, GREEN, LEVEL_POWER}) pinMode(pin, OUTPUT);
    setLed("off");

    memory.begin("trap");
    trap.drain = (Drain)memory.getUChar("drain", 0);
    trap.filled = memory.getBool("filled", false);
    trap.grown = memory.getDouble("grown", 0);
    savedTime = memory.getLong64("time", 0);

    tube.attach(SERVO);
    tube.write(trap.drain == Drain::CLOSED ? TUBE_UP : TUBE_DOWN);

    dht.begin();
    probe.begin();
    probe.setWaitForConversion(false);  // measure in the background
    probe.requestTemperatures();

#if MQTT_PORT == 8883
    network.setCACert(BROKER_CA);  // so it only talks to the real broker
    network.setHandshakeTimeout(MQTT_SOCKET_TIMEOUT);  // seconds, as for every broker answer
#endif
    broker.setServer(MQTT_HOST, MQTT_PORT);
    broker.setBufferSize(MESSAGE_SIZE);
    broker.setCallback(onAnswer);
    WiFi.mode(WIFI_STA);
    WiFi.setAutoReconnect(true);
    WiFi.begin(WIFI_NAME, WIFI_PASSWORD);
    lastTick = millis();
}

void loop() {
    broker.loop();  // receives answers and keeps the connection open
    uint32_t now = millis();
    uint32_t every = measureEvery(intervalSeconds, trap.drain == Drain::DRAINING);
    // The DHT11 needs about 2 seconds between readings.
    uint32_t dhtEvery = std::max(every, (uint32_t)2);
    if (now - lastDht >= dhtEvery * 1000 + 100) {
        lastDht = now;
        dht.read(true);
        remember(airTemp, dht.readTemperature(), samplesToKeep(intervalSeconds, dhtEvery));
        remember(humidity, dht.readHumidity(), samplesToKeep(intervalSeconds, dhtEvery));
    }
    if (now - lastTick >= every * 1000) {
        // All the time since the last measurement counts, also time spent waiting for the broker.
        uint32_t seconds = (now - lastTick) / 1000;
        lastTick += seconds * 1000;
        // The probe measures in the background, so this is the value it measured last time.
        remember(waterTemp, probe.getTempCByIndex(0), samplesToKeep(intervalSeconds, every));
        probe.requestTemperatures();
        readLevel();
        bool wasFilled = trap.filled;
        if (trap.update(clean(level, WATER_LEVEL), clean(waterTemp, WATER_TEMP, true), DRY_BELOW,
                        seconds * SAFETY_SPEED)) {
            // The trap changed by itself, so set its light too. The server corrects it if needed.
            setLed(trap.drain == Drain::DRAINING ? "blue" : "red");
            Serial.println(trap.drain == Drain::DRAINING ? "Safety limit reached: draining by itself"
                                                         : "The trap is empty");
            moveTube();
            news = true;
        }
        if (trap.filled != wasFilled) news = true;
    }
    if (now - lastSaved >= SAVE_EVERY * 1000) saveTrap();
    // Send when it is time. If the connection was lost, try again within a minute, because
    // Allow cannot reach a trap that is not connected.
    bool due = news || !broker.connected() || now - lastSent >= intervalSeconds * 1000;
    uint32_t pause = std::min(intervalSeconds, (uint32_t)60);
    if (due && now - lastTry >= pause * 1000 && waterTemp.size() >= 5 && airTemp.size() >= 3) {
        lastTry = now;
        if (send()) {
            lastSent = now;
            news = false;
        }
    }
}
