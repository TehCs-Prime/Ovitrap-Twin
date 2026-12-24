// The trap's own rules. No board code here, so they can be tested on a laptop.
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <deque>
#include <string>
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

// --- How often to measure ----------------------------------------------------------

// Real use: once a minute, because water temperature changes slowly and eggs take days to hatch.
// Demo, and while draining: once a second. The server chooses with the sending interval.
inline uint32_t measureEvery(uint32_t sendEvery, bool draining) {
    return sendEvery > 60 && !draining ? 60 : 1;
}

// Keep every measurement since the last message: 15 minutes at one a minute is 15. At least 3,
// so one bad sample does no harm. The server accepts at most 50.
inline size_t samplesToKeep(uint32_t sendEvery, uint32_t every) {
    return std::max<size_t>(3, std::min<size_t>(sendEvery / every, 50));
}

inline void remember(std::vector<float>& samples, float value, size_t keep) {
    samples.push_back(value);
    while (samples.size() > keep) samples.erase(samples.begin());
}

// --- Egg growth: the same formulas as cloud/app/twin.py (Valdez et al. 2017) -------
// `double`, because one second of growth is too small for a float to add up correctly.

const float FASTEST_WATER = 33;     // C. The first pupa comes soonest at this steady temperature
const double PUPA_MARGIN_DAYS = 1;  // drain by itself this long before the first pupa

inline double growthPerDay(double celsius, double r, double ha, double hh, double half) {
    double kelvin = celsius + 273.15, gas = 1.987;
    return r * kelvin / 298 * std::exp(ha / gas * (1.0 / 298 - 1 / kelvin)) /
           (1 + std::exp(hh / gas * (1 / half - 1 / kelvin)));
}
inline double eggGrowth(double c) { return growthPerDay(c, 0.24, 10798, 100000, 14184); }
inline double larvaGrowth(double c) { return growthPerDay(c, 0.2088, 26018, 55990, 304.6); }

// --- Drain and the safety limit --------------------------------------------------

enum class Drain : uint8_t { CLOSED, DRAINING, OPEN };

// Everything here is saved on the board, so it survives a restart.
struct Trap {
    Drain drain = Drain::CLOSED;
    bool filled = false;  // the growth clock is running
    double grown = 0;     // 0 = eggs just laid, 1 = hatched, 2 = pupa
    float water = FASTEST_WATER;  // the temperature used last

    // Eggs are taken to be laid when water is added. Without a temperature, the fastest growth
    // is used, so a broken sensor drains the trap early and never late.
    void grow(float temperature, uint32_t seconds) {
        water = std::isnan(temperature) ? FASTEST_WATER : temperature;
        while (seconds && grown < 2) {
            uint32_t step = std::min(seconds, (uint32_t)3600);
            double rate = grown < 1 ? eggGrowth(water) : larvaGrowth(water);
            grown = std::min(2.0, grown + rate * step / 86400);
            seconds -= step;
        }
    }

    // Days until the trap drains by itself, if the water stays as it is now.
    double daysLeft() const {
        double egg = std::max(1 - grown, 0.0), larva = std::min(2 - grown, 1.0);
        return egg / eggGrowth(water) + larva / larvaGrowth(water) - PUPA_MARGIN_DAYS;
    }

    // Call after every measurement, with the seconds since the one before. A failed sensor gives
    // NOTHING. Returns true if the drain changed. Works without internet or staff.
    bool update(float level, float temperature, float dryBelow, uint32_t seconds) {
        bool known = !std::isnan(level), dry = known && level < dryBelow;
        Drain before = drain;
        if (drain == Drain::CLOSED) {
            // In a dry trap the probe measures air, not water.
            if (filled) grow(dry ? NOTHING : temperature, seconds);
            else if (known && !dry) filled = true;
            if (filled && daysLeft() <= 0) startDrain();
        } else if (drain == Drain::DRAINING && dry) {
            drain = Drain::OPEN;
        }
        return drain != before;
    }

    void startDrain() {
        if (drain == Drain::CLOSED) drain = Drain::DRAINING;
    }

    // Staff put in a clean stick. The clock starts again when water is added.
    void closeDrain() {
        drain = Drain::CLOSED;
        filled = false;
        grown = 0;
    }

    // Add the time the board was switched off, once the server has told us the time.
    void addTimeOff(uint32_t seconds) {
        if (filled) grow(NOTHING, seconds);
    }
};

// --- Commands ---------------------------------------------------------------------

// The server repeats a command until we report it, and an older answer can arrive after a newer
// one. Remembering the last few IDs makes sure that each command is done only once.
class DoneCommands {
    std::deque<std::string> ids;

public:
    static const size_t KEEP = 20;  // design choice: far more than are ever waiting at once

    bool isNew(const std::string& id) const {
        return std::find(ids.begin(), ids.end(), id) == ids.end();
    }
    void add(const std::string& id) {
        ids.push_back(id);
        if (ids.size() > KEEP) ids.pop_front();
    }
    std::string last() const { return ids.empty() ? "" : ids.back(); }
};
