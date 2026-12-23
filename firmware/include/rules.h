// The trap's own rules. No board code here, so they can be tested on a laptop.
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <vector>

// --- Cleaning: the same rules as cloud/app/cleaning.py -------------------------

struct Limits { float low, high; };
const Limits WATER_TEMP = {0, 60}, AIR_TEMP = {0, 50}, HUMIDITY = {0, 100}, WATER_LEVEL = {0, 4095};
const float NOTHING = NAN;  // a sensor gave no value

// Reject impossible samples, then take the median. Fewer than 2 good samples gives NOTHING.
inline float clean(const std::vector<float>& samples, Limits limits, bool isWaterProbe = false) {
    std::vector<float> good;
    for (float value : samples) {
        bool startUpValue = isWaterProbe && value == 85;  // the probe shows 85 before measuring
        if (!std::isnan(value) && value >= limits.low && value <= limits.high && !startUpValue)
            good.push_back(value);
    }
    if (good.size() < 2) return NOTHING;
    std::sort(good.begin(), good.end());
    size_t middle = good.size() / 2;
    return good.size() % 2 ? good[middle] : (good[middle - 1] + good[middle]) / 2;
}

// --- Drain and the 5-day limit ---------------------------------------------------

enum class Drain : uint8_t { CLOSED, DRAINING, OPEN };

// Everything here is saved on the board, so it survives a restart.
struct Trap {
    Drain drain = Drain::CLOSED;
    bool filled = false;         // the 5 days are running
    uint32_t secondsFilled = 0;  // time since water was added

    // Call once a second. `level` is NOTHING if the sensor failed. Returns true if the drain
    // changed. Works without internet: nobody has to press anything.
    bool everySecond(float level, float dryBelow, uint32_t limitSeconds) {
        bool known = !std::isnan(level), dry = known && level < dryBelow;
        Drain before = drain;
        if (drain == Drain::CLOSED) {
            if (filled) secondsFilled++;
            else if (known && !dry) filled = true;
            if (filled && secondsFilled >= limitSeconds) startDrain();
        } else if (drain == Drain::DRAINING && dry) {
            drain = Drain::OPEN;
        }
        return drain != before;
    }

    void startDrain() {
        if (drain == Drain::CLOSED) drain = Drain::DRAINING;
    }

    // Staff put in a clean stick. The 5 days start again when water is added.
    void closeDrain() {
        drain = Drain::CLOSED;
        filled = false;
        secondsFilled = 0;
    }

    // Add the time the board was switched off, once the server has told us the time.
    void addTimeOff(uint32_t seconds) {
        if (filled) secondsFilled += seconds;
    }
};
