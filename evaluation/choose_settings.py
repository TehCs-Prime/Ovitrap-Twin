"""Choose the egg counter settings, using the 200 dev photos only.

python evaluation/choose_settings.py

1. Measure every dark spot in every dev photo.
2. Try every combination of the values in RANGES and compare each total with the technician's.
3. Check honestly with 5 groups: choose on 4 groups, measure the error on the 5th, rotate.
4. Print the combination with the lowest average error on all 200 dev photos (LOOSE).
5. Try different values of MANY_EGGS for switching from STRICT to LOOSE.
"""
import csv
import itertools
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "data" / "ovitrap_photos"
sys.path.insert(0, str(HERE.parent / "cloud"))
from app.egg_counter import (  # noqa: E402
    LOOSE, MANY_EGGS, STRICT, Settings, count_photo, darkness_map, find_egg_area, find_stick, measure_spots)

WINDOWS, DARKS = (21, 31, 41, 61), (0.25, 0.30, 0.35, 0.40)
RANGES = {
    "darkest": (0.4, 0.5, 0.6),
    "min_area": (25, 35, 45),
    "max_thickness": (10, 12, 14, 16),
    "min_solid": (0.75, 0.80, 0.85, 0.90),
    "min_long": (1.6, 1.8, 2.0, 2.2, 2.4),
    "max_area": (200, 400, 800, 1600),
    "egg_area": (40, 50, 60, 70, 80),
}
SWITCHES = (3, 5, 8, 10, 12, 15, 20, 25, 30, 40)
COMBINATIONS = list(itertools.product(*RANGES.values()))
MEASURES = ("area", "darkest", "thickness", "solid", "long")


def load(part):
    """Returns the codes, technician counts and groups of the "dev" or "test" photos."""
    with (HERE / "split.csv").open(newline="") as file:
        rows = [r for r in csv.DictReader(file) if r["part"] == part]
    with (DATA / "observed_egg_counts.csv").open(newline="") as file:
        seen = {r["code"]: int(r["count_obs"]) for r in csv.DictReader(file)}
    codes = [r["code"] for r in rows]
    return codes, np.array([seen[c] for c in codes]), np.array([int(r["group"] or 0) for r in rows])


def open_photo(code):
    return cv2.imread(str(DATA / "pics" / "ovitrap_sample_pics" / f"{code}.JPEG"))


def measure(code):
    cv2.setNumThreads(1)
    stick, mask = find_stick(open_photo(code))
    area = find_egg_area(stick, mask)
    result = {}
    for window in WINDOWS:
        darkness = darkness_map(stick[:len(area)], window) * area
        for dark in DARKS:
            spots, _ = measure_spots(darkness, dark)
            result[window, dark] = np.array(
                [[s[m] for m in MEASURES] for s in spots]).reshape(-1, len(MEASURES))
    return result


def try_all(tables):
    """Egg totals for every combination (rows) and photo (columns). Same rules as is_egg."""
    photo = np.repeat(np.arange(len(tables)), [len(t) for t in tables])
    area, darkest, thickness, solid, long = np.concatenate(tables).T
    totals = np.empty((len(COMBINATIONS), len(tables)), np.float32)
    for i, (dk, low, thick, sol, lon, high, egg) in enumerate(COMBINATIONS):
        keep = ((darkest >= dk) & (area >= low) & (area <= high) & (thickness <= thick)
                & (solid >= sol) & ((area > 1.5 * egg) | (long >= lon)))
        totals[i] = np.bincount(
            photo[keep], np.maximum(1, np.rint(area[keep] / egg)), len(tables))
    return totals


def full_count(code):
    cv2.setNumThreads(1)
    return count_photo(open_photo(code))[0]


def report(seen, counted, guess):
    miss = counted - seen
    print(f"  photos: {len(seen)}")
    print(f"  average error: {np.abs(miss).mean():.2f} eggs")
    print(f"  middle error: {np.median(np.abs(miss)):.1f} eggs")
    print(f"  over (+) or under (-) on average: {miss.mean():+.1f} eggs")
    print(f"  within 20% of the technician: {np.mean(np.abs(miss) <= 0.2 * seen):.0%}")
    print(f"  average error if we always guess {guess:.0f}: {np.abs(guess - seen).mean():.2f} eggs")
    for low, high in ((1, 3), (4, 10), (11, 50), (51, 999)):
        q = (seen >= low) & (seen <= high)
        print(f"  {low}-{high} eggs: {q.sum()} photos, average error {np.abs(miss[q]).mean():.1f}, "
              f"over (+) or under (-) {miss[q].mean():+.1f}")


if __name__ == "__main__":
    codes, seen, group = load("dev")
    keys = list(itertools.product(WINDOWS, DARKS))
    with ProcessPoolExecutor(6) as pool:
        measured = list(pool.map(measure, codes, chunksize=5))
        totals = np.concatenate(list(pool.map(try_all, [[m[k] for m in measured] for k in keys])))
        used = np.array(list(pool.map(full_count, codes, chunksize=5)))
    error = np.abs(totals - seen)

    def settings(index):
        key, rest = divmod(int(index), len(COMBINATIONS))
        return Settings(*keys[key], **dict(zip(RANGES, COMBINATIONS[rest])))

    print(f"{len(totals)} combinations on {len(codes)} dev photos")
    held_out, guess = np.zeros(len(codes)), np.zeros(len(codes))
    for number in range(1, 6):
        out = group == number
        best = error[:, ~out].mean(axis=1).argmin()
        held_out[out] = error[best, out]
        guess[out] = np.abs(np.median(seen[~out]) - seen[out])
        print(f"group {number}: average error {held_out[out].mean():.1f}, guess {guess[out].mean():.1f}")
    print(f"5 groups together: average error {held_out.mean():.1f}, middle error "
          f"{np.median(held_out):.1f}, guessing the middle count {guess.mean():.1f}")

    best = error.mean(axis=1).argmin()
    print(f"\nBest on all dev, average error {error[best].mean():.2f}:\n{settings(best)}")
    print("Same as LOOSE in egg_counter.py:", settings(best) == LOOSE)
    print("\nChanging one setting at a time (* = best):")
    names = ["window", "dark", *RANGES]
    grid = error.mean(axis=1).reshape(len(WINDOWS), len(DARKS), *map(len, RANGES.values()))
    at = np.unravel_index(best, grid.shape)
    for axis, (name, values) in enumerate(zip(names, (WINDOWS, DARKS, *RANGES.values()))):
        line = [grid[at[:axis] + (i,) + at[axis + 1:]] for i in range(len(values))]
        print(f"  {name:14}", "  ".join(
            f"{v}: {e:.2f}{'*' if i == at[axis] else ''}" for i, (v, e) in enumerate(zip(values, line))))

    def mix(few, many, switch):
        return np.where(totals[few] >= switch, totals[many], totals[few])

    def position(s):
        values = tuple(getattr(s, name) for name in RANGES)
        return keys.index((s.window, s.dark)) * len(COMBINATIONS) + COMBINATIONS.index(values)

    strict, loose = position(STRICT), position(LOOSE)
    print("\nSwitching from STRICT to LOOSE at this many eggs:")
    for switch in SWITCHES:
        print(f"  {switch}: {np.abs(mix(strict, loose, switch) - seen).mean():.2f}")

    # The fair check of the mix: both settings and the switch are chosen without the 5th group.
    held_out = np.zeros(len(codes))
    for number in range(1, 6):
        out = group == number
        single = error[:, ~out].mean(axis=1).argmin()
        few = error[:, ~out & (seen <= 10)].mean(axis=1).argmin()
        many = error[:, ~out & (seen > 10)].mean(axis=1).argmin()
        choices = [mix(f, many, switch) for f in (few, single) for switch in SWITCHES]
        chosen = min(choices, key=lambda c: np.abs(c - seen)[~out].mean())
        held_out[out] = np.abs(chosen - seen)[out]
    print(f"Mix, 5 groups together: average error {held_out.mean():.1f}")

    assert np.array_equal(used, mix(strict, loose, MANY_EGGS)), "the search and count_photo differ"
    print("\nThe finished counter on dev:")
    report(seen, used, np.median(seen))
