#include <unity.h>
#include "rules.h"

const uint32_t HOUR = 3600;  // most tests measure once an hour
const float WET = 1800, DRY = 80, DRY_BELOW = 500;
void setUp() {}
void tearDown() {}

void bad_samples_are_rejected() {
    TEST_ASSERT_EQUAL_FLOAT(28.4, clean({28.4, 28.5, -127, 28.4, 28.4}, WATER_TEMP, true));
    TEST_ASSERT_EQUAL_FLOAT(28.0, clean({85, 28, 28}, WATER_TEMP, true));
    TEST_ASSERT_EQUAL_FLOAT(85, clean({85, 85, 85}, HUMIDITY));  // 85% humidity is normal
    TEST_ASSERT_EQUAL_FLOAT(29.5, clean({29, 30}, AIR_TEMP));
}
void one_good_sample_is_not_enough() {
    TEST_ASSERT_TRUE(std::isnan(clean({28, -127, -127, -127, -127}, WATER_TEMP, true)));
    TEST_ASSERT_TRUE(std::isnan(clean({NOTHING, NOTHING, NOTHING}, HUMIDITY)));
}
// Hours until the trap drains by itself, at a steady water temperature.
int hoursToDrain(float water) {
    Trap trap;
    trap.update(WET, water, DRY_BELOW, HOUR);  // water is added
    int hours = 0;
    while (trap.drain == Drain::CLOSED && hours < 1000) {
        trap.update(WET, water, DRY_BELOW, HOUR);
        hours++;
    }
    return hours;
}
// Expected values: cloud/app/twin.py with the same steps.
void limit_follows_the_water_like_the_server() {
    TEST_ASSERT_EQUAL(226, hoursToDrain(24));
    TEST_ASSERT_EQUAL(145, hoursToDrain(29));
    TEST_ASSERT_EQUAL(127, hoursToDrain(33));
}
void a_failed_probe_counts_as_the_fastest_growth() {
    TEST_ASSERT_EQUAL(hoursToDrain(FASTEST_WATER), hoursToDrain(NOTHING));
    TEST_ASSERT_TRUE(hoursToDrain(NOTHING) < hoursToDrain(29));
}
void seconds_add_up_to_the_same_growth_as_hours() {
    Trap seconds, hours;
    for (int s = 0; s < 5 * 24 * 3600; s++) seconds.grow(29, 1);
    hours.grow(29, 5 * 24 * 3600);
    TEST_ASSERT_TRUE(std::fabs(seconds.grown - hours.grown) < 0.001);
}
void the_clock_waits_for_water() {
    Trap trap;
    for (int h = 0; h < 1000; h++) trap.update(DRY, 29, DRY_BELOW, HOUR);
    TEST_ASSERT_TRUE(trap.drain == Drain::CLOSED && !trap.filled);
}
void a_failed_level_sensor_does_not_stop_the_limit() {
    Trap trap;
    trap.update(WET, 29, DRY_BELOW, HOUR);
    for (int h = 0; h < 200; h++) trap.update(NOTHING, 29, DRY_BELOW, HOUR);
    TEST_ASSERT_TRUE(trap.drain == Drain::DRAINING);  // never claims to be empty without knowing
}
void drain_then_clean_stick_starts_again() {
    Trap trap;
    trap.update(WET, 29, DRY_BELOW, HOUR);
    trap.update(WET, 29, DRY_BELOW, HOUR);
    trap.startDrain();
    TEST_ASSERT_FALSE(trap.update(WET, 29, DRY_BELOW, 1));
    TEST_ASSERT_TRUE(trap.update(DRY, 29, DRY_BELOW, 1));
    trap.startDrain();  // a repeated command changes nothing
    TEST_ASSERT_TRUE(trap.drain == Drain::OPEN);
    trap.closeDrain();
    trap.update(DRY, 29, DRY_BELOW, 1);
    TEST_ASSERT_FALSE(trap.filled);
    trap.update(WET, 29, DRY_BELOW, 1);
    TEST_ASSERT_TRUE(trap.filled && trap.grown == 0);
}
void time_switched_off_counts() {
    Trap trap;
    trap.addTimeOff(50 * HOUR);
    TEST_ASSERT_TRUE(trap.grown == 0);  // no water yet
    trap.update(WET, 29, DRY_BELOW, 1);
    trap.addTimeOff(10 * 24 * HOUR);
    TEST_ASSERT_TRUE(trap.update(WET, 29, DRY_BELOW, 1));
}
void each_command_is_done_once_even_if_an_old_answer_comes_late() {
    DoneCommands done;
    TEST_ASSERT_TRUE(done.last().empty());
    done.add("cmd-0005");
    done.add("cmd-0006");
    TEST_ASSERT_FALSE(done.isNew("cmd-0005"));  // late answer that still lists 5
    TEST_ASSERT_TRUE(done.isNew("cmd-0007"));
    TEST_ASSERT_EQUAL_STRING("cmd-0006", done.last().c_str());
    for (int i = 0; i < 100; i++) done.add("x" + std::to_string(i));
    TEST_ASSERT_TRUE(done.isNew("cmd-0006"));  // the list stays short
    TEST_ASSERT_FALSE(done.isNew("x99"));
}
void real_use_measures_once_a_minute_and_sends_all_of_it() {
    TEST_ASSERT_EQUAL(60, measureEvery(900, false));
    TEST_ASSERT_EQUAL(1, measureEvery(900, true));  // draining: see quickly that it is empty
    TEST_ASSERT_EQUAL(1, measureEvery(15, false));  // demo
    TEST_ASSERT_EQUAL(15, samplesToKeep(900, 60));
    TEST_ASSERT_EQUAL(15, samplesToKeep(15, 1));  // the demo sends the same number of values
    TEST_ASSERT_EQUAL(3, samplesToKeep(5, 2));
    TEST_ASSERT_EQUAL(50, samplesToKeep(86400, 60));
    std::vector<float> samples;
    for (int i = 1; i <= 20; i++) remember(samples, i, 15);
    TEST_ASSERT_TRUE(samples.size() == 15 && samples.front() == 6 && samples.back() == 20);
    remember(samples, 21, 5);
    TEST_ASSERT_TRUE(samples.size() == 5 && samples.front() == 17);
}
void minutes_add_up_to_the_same_growth_as_seconds() {
    Trap minutes, seconds;
    minutes.filled = seconds.filled = true;
    for (int m = 0; m < 5 * 24 * 60; m++) minutes.update(WET, 29, DRY_BELOW, 60);
    for (int s = 0; s < 5 * 24 * 3600; s++) seconds.update(WET, 29, DRY_BELOW, 1);
    TEST_ASSERT_TRUE(std::fabs(minutes.grown - seconds.grown) < 0.001);
}

int main() {
    UNITY_BEGIN();
    RUN_TEST(bad_samples_are_rejected);
    RUN_TEST(one_good_sample_is_not_enough);
    RUN_TEST(limit_follows_the_water_like_the_server);
    RUN_TEST(a_failed_probe_counts_as_the_fastest_growth);
    RUN_TEST(seconds_add_up_to_the_same_growth_as_hours);
    RUN_TEST(the_clock_waits_for_water);
    RUN_TEST(a_failed_level_sensor_does_not_stop_the_limit);
    RUN_TEST(drain_then_clean_stick_starts_again);
    RUN_TEST(time_switched_off_counts);
    RUN_TEST(each_command_is_done_once_even_if_an_old_answer_comes_late);
    RUN_TEST(real_use_measures_once_a_minute_and_sends_all_of_it);
    RUN_TEST(minutes_add_up_to_the_same_growth_as_seconds);
    return UNITY_END();
}
