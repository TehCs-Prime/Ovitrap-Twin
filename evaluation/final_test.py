"""The final test: the frozen counter on the 100 test photos. Run once, after all choices are made.

python evaluation/final_test.py

It refuses to run again, because changing the counter after seeing the result would make the test
unfair. A photo where no stick is found is scored as 0 eggs and listed.
"""
import csv
import hashlib
from concurrent.futures import ProcessPoolExecutor

import cv2
import numpy as np
from choose_settings import HERE, load, open_photo, report

from app.egg_counter import PhotoProblem, count_photo

COUNTS = HERE / "results" / "test_counts.csv"


def count(code):
    cv2.setNumThreads(1)
    try:
        return count_photo(open_photo(code))[0]
    except PhotoProblem:
        return None


if __name__ == "__main__":
    if COUNTS.exists():
        raise SystemExit("The final test was already run. See evaluation/results/.")
    guess = np.median(load("dev")[1])  # chosen on dev, like everything else
    codes, seen, _ = load("test")
    with ProcessPoolExecutor(6) as pool:
        counted = list(pool.map(count, codes, chunksize=5))
    with COUNTS.open("w", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["code", "technician", "counted"])
        writer.writerows(zip(codes, seen, counted))
    code = (HERE.parent / "cloud" / "app" / "egg_counter.py").read_bytes()
    print("Final test. egg_counter.py fingerprint:", hashlib.sha256(code).hexdigest()[:16])
    print("  no stick found:", [c for c, n in zip(codes, counted) if n is None] or "none")
    report(seen, np.array([n or 0 for n in counted]), guess)
