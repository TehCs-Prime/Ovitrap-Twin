"""Photo of the stick in -> clean white picture with dark eggs -> egg count. See count_photo.

Fixed image processing rules, not a trained model. They cannot prove that a dark spot is an egg.
"""
from dataclasses import dataclass

import cv2
import numpy as np

# Every stick is resized to this width, so an egg is about the same size in every photo.
# 400 is close to the real width in the dev photos (middle value 365 pixels).
STICK_WIDTH = 400
# If there are no pen marks: the middle distance from tip to marks on the dev photos.
USUAL_MARK_DISTANCE = 3.4  # in stick widths
# Eggs are about 14 pixels long at this size, so a dark area that a 15 pixel circle fits inside
# is too thick to be an egg.
THICK = 15
EDGE = 4  # pixels left out along the edge of the stick, where there is often a shadow


@dataclass(frozen=True)
class Settings:
    """Areas and thickness are in pixels on a stick 400 pixels wide."""
    window: int           # size of the area used to judge the wood around a pixel
    dark: float           # a pixel this much darker than the wood is part of a spot
    darkest: float        # an egg has at least one point this dark
    min_area: int         # smaller spots are specks
    max_area: int         # bigger spots are dirt or pen marks
    max_thickness: int    # thicker spots are dirt or pen marks
    min_solid: float      # 1 = smooth oval; low = ragged dirt
    min_long: float       # a single egg is at least this many times longer than wide
    egg_area: int         # area of one egg, used to split touching eggs


# Both were chosen by trying combinations on the 200 dev photos (evaluation/choose_settings.py).
# STRICT ignores more dirt, so it is better when there are few eggs. It had the lowest average
# error before pen marks were removed in step 2.
STRICT = Settings(window=31, dark=0.35, darkest=0.6, min_area=35, max_area=400, max_thickness=10,
                  min_solid=0.80, min_long=2.0, egg_area=60)
# LOOSE finds more eggs, so it is better when there are many. It has the lowest average error now.
LOOSE = Settings(window=41, dark=0.35, darkest=0.5, min_area=35, max_area=800, max_thickness=14,
                 min_solid=0.85, min_long=1.8, egg_area=60)
# If STRICT finds this many eggs or more, LOOSE is used. Best of 10 values tried on dev.
MANY_EGGS = 10


def find_stick(photo, scanned=False):
    """Step 1. Find the stick and return it upright, always STICK_WIDTH pixels wide.

    Returns the straightened stick and a mask that is 1 on the wood, or None if there is no stick.
    scanned: nobody aimed this photo, so a shape at the side, like a table edge, is not a stick.
    """
    scale = 800 / max(photo.shape[:2])
    small = cv2.resize(photo, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    lab = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2LAB), (0, 0), 2).astype(np.float32)
    height, width = small.shape[:2]

    # The left and right edges of the photo show the background. Compare colour, not brightness,
    # so a shadow on the background is not mistaken for the stick.
    edge = width // 20
    sides = np.concatenate([lab[:, :edge], lab[:, -edge:]], axis=1).reshape(-1, 3)
    background = np.median(sides, axis=0)
    difference = np.hypot(lab[..., 1] - background[1], lab[..., 2] - background[2])
    difference = np.clip(difference * 4, 0, 255).astype(np.uint8)
    _, mask = cv2.threshold(difference, 0, 1, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    total, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
    if total < 2:
        return None
    biggest = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    mask = (labels == biggest).astype(np.uint8)

    # Fit a straight line to each long side, using only rows with the usual width. This leaves
    # out the round tip and anything standing behind the bottom of the stick.
    rows = np.flatnonzero(mask.any(axis=1))
    left = mask[rows].argmax(axis=1)
    right = width - mask[rows][:, ::-1].argmax(axis=1)
    usual = np.median(right - left)
    good = np.abs(right - left - usual) < 0.1 * usual
    if good.sum() < 2 * usual or usual > 0.7 * width:
        return None  # not a long, narrow, upright shape
    if scanned and (np.median(left[good]) <= edge or np.median(right[good]) >= width - edge):
        return None  # its long sides must be inside the photo. What is under the stick may be wider
    left_line = np.polyfit(rows[good], left[good], 1)
    right_line = np.polyfit(rows[good], right[good], 1)

    top, bottom = int(rows[0]), int(rows[-1] + 1)
    corners = np.float32([
        [np.polyval(line, y) / scale, y / scale]
        for line, y in ((left_line, top), (right_line, top), (right_line, bottom),
                        (left_line, bottom))
    ])
    length = round((bottom - top) * STICK_WIDTH / usual)
    target = np.float32([[0, 0], [STICK_WIDTH, 0], [STICK_WIDTH, length], [0, length]])
    warp = cv2.getPerspectiveTransform(corners, target)
    stick = cv2.warpPerspective(photo, warp, (STICK_WIDTH, length))
    full_mask = cv2.resize(mask, (photo.shape[1], photo.shape[0]), interpolation=cv2.INTER_LINEAR)
    return stick, cv2.warpPerspective(full_mask, warp, (STICK_WIDTH, length))


def darkness_map(stick, window):
    """Step 3. How much darker each pixel is than the wood around it: 0 = the same, 1 = black."""
    gray = cv2.cvtColor(stick, cv2.COLOR_BGR2GRAY)
    wood = cv2.medianBlur(gray, window).astype(np.float32)  # eggs are too small to change it
    return np.clip(1 - gray / np.maximum(wood, 1), 0, 1)


def find_egg_area(stick, mask):
    """Step 2. Keep the wood from the tip down to the pen marks, without pen and other thick dirt."""
    w = STICK_WIDTH
    dark = (darkness_map(stick, 151) > 0.5).astype(np.uint8)  # ink is much darker than wood
    circle = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (THICK, THICK))
    thick = cv2.dilate(cv2.morphologyEx(dark, cv2.MORPH_OPEN, circle), circle)
    dark = dark.astype(np.float32)
    sides = []
    for strip in (dark[:, w // 50:w // 8], dark[:, -w // 8:-w // 50]):
        rows = cv2.blur(strip.mean(axis=1).reshape(-1, 1), (1, w // 25))
        # The two marks are rarely level, so let each one match a little higher or lower.
        sides.append(cv2.dilate(rows, np.ones((w // 5, 1), np.uint8)).ravel())
    both = np.minimum(*sides)
    both[:w] = 0  # the marks are never this close to the tip
    end = int(both.argmax())
    # Real marks scored 0.45 or more on the dev photos; the one stick without marks scored 0.06.
    if both[end] < 0.25:
        end = round(USUAL_MARK_DISTANCE * w)
    area = cv2.copyMakeBorder(mask[:end] * (1 - thick[:end]), 1, 0, 1, 1, cv2.BORDER_CONSTANT)
    return cv2.erode(area, np.ones((2 * EDGE + 1, 2 * EDGE + 1), np.uint8))[1:, 1:-1]


def measure_spots(darkness, limit):
    """Find every separate dark spot and measure it."""
    dark = (darkness >= limit).astype(np.uint8)
    total, labels, stats, _ = cv2.connectedComponentsWithStats(dark)
    depth = cv2.distanceTransform(
        cv2.copyMakeBorder(dark, 1, 1, 1, 1, cv2.BORDER_CONSTANT), cv2.DIST_L2, 5)[1:-1, 1:-1]
    spots = []
    for number in range(1, total):
        x, y, w, h, area = (int(v) for v in stats[number])
        if area < 12:
            continue  # far below any egg size we try; skipping these saves time
        box = (slice(y, y + h), slice(x, x + w))
        shape = labels[box] == number
        doubled = cv2.resize(shape.astype(np.uint8), None, fx=2, fy=2,
                             interpolation=cv2.INTER_NEAREST)
        outline_area = cv2.contourArea(cv2.convexHull(cv2.findNonZero(doubled))) / 4
        rows, columns = np.nonzero(shape)
        spread = np.linalg.eigvalsh(np.cov(np.stack([columns, rows]).astype(float)) + np.eye(2) / 12)
        spots.append({
            "number": number, "box": (x, y, w, h), "area": area,
            "darkest": float(darkness[box][shape].max()),
            "thickness": 2 * float(depth[box][shape].max()),
            "solid": area / max(outline_area, 1),
            "long": float(np.sqrt(spread[1] / spread[0])),
        })
    return spots, labels


def is_egg(spot, s):
    """Step 4. Keep a spot only if its darkness, size and shape fit an egg."""
    single = spot["area"] <= 1.5 * s.egg_area  # nearer to one egg than two
    return (spot["darkest"] >= s.darkest and s.min_area <= spot["area"] <= s.max_area
            and spot["thickness"] <= s.max_thickness and spot["solid"] >= s.min_solid
            and (not single or spot["long"] >= s.min_long))


def eggs_in(spot, s):
    """Step 5. A normal spot is 1 egg. A bigger one is several touching eggs."""
    return max(1, round(spot["area"] / s.egg_area))


def draw_labels(picture, eggs, total):
    """Number the eggs and write the total above. A touching group shows a range, such as 4-5."""
    zoom = 2  # so the numbers are readable
    drawn = cv2.resize(picture, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_NEAREST)
    number = 1
    for spot in eggs:
        x, y, w, h = (zoom * v for v in spot["box"])
        last = number + spot["eggs"] - 1
        text = str(number) if last == number else f"{number}-{last}"
        cv2.rectangle(drawn, (x - 3, y - 3), (x + w + 3, y + h + 3), (0, 0, 255), 1)
        space = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)[0][0] + 6
        left = x + w + 6 if x + w + 6 + space <= drawn.shape[1] else x - space
        cv2.putText(drawn, text, (left, y + 12), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (200, 0, 0), 1)
        number = last + 1
    drawn = cv2.copyMakeBorder(drawn, 50, 0, 0, 0, cv2.BORDER_CONSTANT, value=(255, 255, 255))
    cv2.putText(drawn, f"Eggs: {total}", (10, 36), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (0, 0, 0), 2)
    return drawn


class PhotoProblem(ValueError):
    """The photo cannot be counted. This is not the same as counting 0 eggs."""


def read_photo(data):
    photo = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR) if data else None
    if photo is None:
        raise PhotoProblem("The file is not a readable JPEG or PNG")
    return photo


def count_with(stick, area, s):
    """Steps 3 to 5 with one group of settings."""
    spots, labels = measure_spots(darkness_map(stick, s.window) * area, s.dark)
    eggs = [spot | {"eggs": eggs_in(spot, s)} for spot in spots if is_egg(spot, s)]
    return sum(spot["eggs"] for spot in eggs), eggs, labels


def count_photo(photo, scanned=False):
    """The whole job. Returns the egg count and a picture of each step, in order."""
    found = find_stick(photo, scanned)
    if found is None:
        raise PhotoProblem("No stick found. Keep it upright on a plain, different colour background")
    stick, mask = found
    area = find_egg_area(stick, mask)
    stick = stick[:len(area)]
    total, eggs, labels = count_with(stick, area, STRICT)
    if total >= MANY_EGGS:
        total, eggs, labels = count_with(stick, area, LOOSE)

    kept = np.isin(labels, [spot["number"] for spot in eggs])
    clean = np.where(kept, 0, 255).astype(np.uint8)
    removed = cv2.cvtColor(clean, cv2.COLOR_GRAY2BGR)
    removed[(labels > 0) & ~kept] = (80, 80, 255)
    return total, {
        "original": photo,
        "stick": stick,
        "dark_spots": np.where(labels > 0, 0, 255).astype(np.uint8),
        "dirt_in_red": removed,
        "clean": clean,
        "counted": draw_labels(cv2.cvtColor(clean, cv2.COLOR_GRAY2BGR), eggs, total),
        "checked_on_photo": draw_labels(stick, eggs, total),
    }


def to_png(image):
    return cv2.imencode(".png", image)[1].tobytes()
