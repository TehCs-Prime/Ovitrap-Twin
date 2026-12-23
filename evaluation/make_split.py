"""Split the 300 photos into 200 dev and 100 test, and dev into 5 groups. Run once.

Dev photos are for building and choosing settings. Test photos are used once, at the end.
Photos of the same trap location (such as NE-9) stay in the same dev group, so a group is never
checked with settings chosen on another photo from the same place.
"""
import csv
import random
from pathlib import Path

HERE = Path(__file__).resolve().parent
COUNTS = HERE.parent / "data" / "ovitrap_photos" / "observed_egg_counts.csv"
OUTPUT = HERE / "split.csv"
SEED = 357  # any fixed number works; it only makes the random split repeatable

if __name__ == "__main__":
    if OUTPUT.exists():
        raise SystemExit("The split already exists. It must not change.")
    codes = sorted(row["code"] for row in csv.DictReader(COUNTS.open(newline="")))
    test = set(random.Random(SEED).sample(codes, 100))

    places = {}
    for code in codes:
        if code not in test:
            places.setdefault(code.split("-", 1)[1], []).append(code)
    names = sorted(places)
    random.Random(SEED).shuffle(names)
    groups = [[] for _ in range(5)]
    for name in names:
        min(groups, key=len).extend(places[name])  # fill the smallest group first

    group_of = {code: number for number, group in enumerate(groups, 1) for code in group}
    with OUTPUT.open("w", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["code", "part", "group"])
        writer.writerows([c, "test" if c in test else "dev", group_of.get(c, "")] for c in codes)
    print("test 100, dev groups:", [len(group) for group in groups])
