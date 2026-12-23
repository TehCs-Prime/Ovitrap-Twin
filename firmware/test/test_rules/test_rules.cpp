#include <unity.h>
#include "rules.h"

const uint32_t LIMIT = 5 * 24 * 3600;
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
void drains_by_itself_after_exactly_5_days() {
    Trap trap;
    trap.everySecond(WET, DRY_BELOW, LIMIT);  // water is added
    for (uint32_t s = 1; s < LIMIT; s++) TEST_ASSERT_FALSE(trap.everySecond(WET, DRY_BELOW, LIMIT));
    TEST_ASSERT_TRUE(trap.everySecond(WET, DRY_BELOW, LIMIT));
    TEST_ASSERT_TRUE(trap.drain == Drain::DRAINING);
}
void the_5_days_wait_for_water() {
    Trap trap;
    for (int s = 0; s < 100; s++) trap.everySecond(DRY, DRY_BELOW, 10);
    TEST_ASSERT_TRUE(trap.drain == Drain::CLOSED && !trap.filled);
}
void a_failed_level_sensor_does_not_stop_the_limit() {
    Trap trap;
    trap.everySecond(WET, DRY_BELOW, 10);
    for (int s = 0; s < 10; s++) trap.everySecond(NOTHING, DRY_BELOW, 10);
    TEST_ASSERT_TRUE(trap.drain == Drain::DRAINING);
    trap.everySecond(NOTHING, DRY_BELOW, 10);
    TEST_ASSERT_TRUE(trap.drain == Drain::DRAINING);  // never claims to be empty without knowing
}
void drain_then_clean_stick_starts_again() {
    Trap trap;
    trap.everySecond(WET, DRY_BELOW, 10);
    trap.startDrain();
    TEST_ASSERT_FALSE(trap.everySecond(WET, DRY_BELOW, 10));
    TEST_ASSERT_TRUE(trap.everySecond(DRY, DRY_BELOW, 10));
    trap.startDrain();  // a repeated command changes nothing
    TEST_ASSERT_TRUE(trap.drain == Drain::OPEN);
    trap.closeDrain();
    trap.everySecond(DRY, DRY_BELOW, 10);
    TEST_ASSERT_FALSE(trap.filled);
    trap.everySecond(WET, DRY_BELOW, 10);
    TEST_ASSERT_TRUE(trap.filled && trap.secondsFilled == 0);
}
void time_switched_off_counts() {
    Trap trap;
    trap.addTimeOff(50);
    TEST_ASSERT_EQUAL_UINT32(0, trap.secondsFilled);  // no water yet
    trap.everySecond(WET, DRY_BELOW, 100);
    trap.addTimeOff(99);
    TEST_ASSERT_TRUE(trap.everySecond(WET, DRY_BELOW, 100));
}

int main() {
    UNITY_BEGIN();
    RUN_TEST(bad_samples_are_rejected);
    RUN_TEST(one_good_sample_is_not_enough);
    RUN_TEST(drains_by_itself_after_exactly_5_days);
    RUN_TEST(the_5_days_wait_for_water);
    RUN_TEST(a_failed_level_sensor_does_not_stop_the_limit);
    RUN_TEST(drain_then_clean_stick_starts_again);
    RUN_TEST(time_switched_off_counts);
    return UNITY_END();
}
