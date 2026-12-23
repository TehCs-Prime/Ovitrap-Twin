"""Check the boundary, found on 2016-2022, against 2023-2025.

python evaluation/check_boundary.py

1. Is a similar share of weeks normal in both periods?
2. Do the big weeks have a reason in the weather?
"""
import csv

import numpy as np
from penang_history import NORMAL_UNTIL, WEEK, WEEKLY, load_weather
from weekly_change_chart import natural_break

from app.twin import NORMAL_CHANGE, describe_change

if __name__ == "__main__":
    times, weather = load_weather()
    ends = {time[:10]: i for i, time in enumerate(times, 1) if i % WEEK == 0}
    with WEEKLY.open(newline="") as file:
        rows = [(r["week_ending"], float(r["adult_change_pct"])) for r in csv.DictReader(file)]

    print(f"Boundary: {NORMAL_CHANGE}%")
    for name, later in (("2016-2022 (found here)", False), ("2023-2025 (check)", True)):
        part = [(day, change) for day, change in rows if (day >= NORMAL_UNTIL) == later]
        changes = np.array([change for _, change in part])
        print(f"\n{name}: {len(part)} weeks, own natural break "
              f"{natural_break(np.abs(changes)):.1f}%")
        for words in ("going down", "normal fluctuation", "going up"):
            weeks = [weather[ends[day] - WEEK:ends[day]] for day, c in part
                     if describe_change(c) == words]
            average = np.mean(weeks, axis=(0, 1))
            print(f"  {words}: {len(weeks)} weeks ({len(weeks) / len(part):.0%}), "
                  f"that week {average[0]:.1f} C, {average[2]:.0f}% humidity")
