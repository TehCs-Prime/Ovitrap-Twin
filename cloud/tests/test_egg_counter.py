"""Checks each rule on drawn sticks. Accuracy on real photos is measured in evaluation/."""
import cv2
import numpy as np
import pytest

from app.egg_counter import STICK_WIDTH, PhotoProblem, count_photo, find_stick, read_photo

LEFT, TOP = 400, 200  # where the stick starts in the drawn photo


def drawn_photo(eggs=(), dirt=(), marks=True):
    """A wooden stick on green. Positions are measured from the stick's top left corner."""
    photo = np.full((2000, 1200, 3), (110, 190, 140), np.uint8)
    cv2.rectangle(photo, (LEFT, TOP), (LEFT + STICK_WIDTH, 1999), (150, 175, 200), -1)
    if marks:
        for x in (0, STICK_WIDTH - 70):
            cv2.rectangle(photo, (LEFT + x, TOP + 1300), (LEFT + x + 70, TOP + 1335), (20, 20, 20), -1)
    for x, y in eggs:  # 5 by 15 pixels, close to the egg area in Settings
        cv2.ellipse(photo, (LEFT + x, TOP + y), (2, 7), 0, 0, 360, (20, 20, 20), -1)
    for x, y, w, h in dirt:
        cv2.rectangle(photo, (LEFT + x, TOP + y), (LEFT + x + w, TOP + y + h), (20, 20, 20), -1)
    return photo


EGGS = [(100, 500), (200, 600), (300, 900)]


def test_counts_separate_eggs():
    assert count_photo(drawn_photo(EGGS))[0] == 3


def test_touching_eggs_are_split():
    assert count_photo(drawn_photo([(200, 600), (200, 613)]))[0] == 2


def test_dirt_is_ignored():
    speck, round_spot, pen = (100, 700, 2, 3), (200, 700, 8, 8), (150, 800, 80, 35)
    assert count_photo(drawn_photo(EGGS, dirt=[speck, round_spot, pen]))[0] == 3


def test_spots_below_the_waterline_marks_are_ignored():
    assert count_photo(drawn_photo(EGGS + [(200, 1500)]))[0] == 3
    # Without marks the usual distance is used: 3.4 stick widths = 1360 pixels.
    assert count_photo(drawn_photo(EGGS + [(200, 1500)], marks=False))[0] == 3


def test_tilted_or_smaller_photo_gives_the_same_count():
    photo = drawn_photo(EGGS)
    turn = cv2.getRotationMatrix2D((600, 1000), 4, 1)
    tilted = cv2.warpAffine(photo, turn, (1200, 2000), borderMode=cv2.BORDER_REPLICATE)
    smaller = cv2.resize(photo, None, fx=0.75, fy=0.75, interpolation=cv2.INTER_AREA)
    for changed in (tilted, smaller):
        assert find_stick(changed)[0].shape[1] == STICK_WIDTH
        assert count_photo(changed)[0] == 3


def test_empty_stick_is_zero_but_no_stick_is_an_error():
    assert count_photo(drawn_photo())[0] == 0
    with pytest.raises(PhotoProblem):
        count_photo(np.full((800, 600, 3), 200, np.uint8))
    for data in (b"", b"not a photo"):
        with pytest.raises(PhotoProblem):
            read_photo(data)


def test_clean_picture_is_white_with_black_eggs():
    clean = count_photo(drawn_photo(EGGS))[1]["clean"]
    assert set(np.unique(clean)) == {0, 255}
    assert (clean == 255).mean() > 0.99


def test_many_eggs_switch_to_the_loose_settings():
    wide = (200, 1100, 11, 27)  # too thick for STRICT, allowed by LOOSE
    few = [(60 + 70 * i, 500) for i in range(4)]
    many = few + [(60 + 70 * i, 700) for i in range(4)] + [(60 + 70 * i, 900) for i in range(4)]
    assert count_photo(drawn_photo(few, dirt=[wide]))[0] == 4
    assert count_photo(drawn_photo(many, dirt=[wide]))[0] > 12


def test_a_scan_does_not_take_a_shape_at_the_side_for_a_stick():
    photo = drawn_photo([])
    at_the_side = np.roll(photo, -int(np.flatnonzero((photo != photo[0, 0]).any(axis=(0, 2)))[0]), axis=1)
    assert find_stick(photo, scanned=True) is not None
    assert find_stick(at_the_side, scanned=True) is None
    photo[1800:] = (20, 20, 20)  # a dark table under the stick, as wide as the photo
    assert find_stick(photo, scanned=True) is not None
