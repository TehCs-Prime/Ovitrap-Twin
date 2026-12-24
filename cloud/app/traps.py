"""The 16 traps on the map. Only trap 1 is real. The places of the others are made up for the demo.

Street and area names: OpenStreetMap.
"""
from typing import NamedTuple


class Place(NamedTuple):
    number: int
    area: str
    street: str
    lat: float
    lon: float


PLACES = [
    Place(1, "USM", "Persiaran Sains", 5.356506, 100.301203),
    Place(2, "USM", "Lengkok Sains", 5.355399, 100.300626),
    Place(3, "Minden Heights", "Cangkat Minden Lorong 11", 5.363476, 100.302106),
    Place(4, "Taman Tun Sardon", "Hilir Pemancar", 5.368407, 100.305343),
    Place(5, "Taman Brown", "Tingkat Permai", 5.370858, 100.301439),
    Place(6, "Gelugor", "Solok Pemancar", 5.374698, 100.306778),
    Place(7, "Bukit Gelugor", "Lorong Bunga Raya", 5.375829, 100.307305),
    Place(8, "Bukit Gelugor", "Jalan Selatan", 5.377586, 100.307443),
    Place(9, "Bukit Gelugor", "Jalan Kaki Bukit", 5.376215, 100.304257),
    Place(10, "Bukit Gelugor", "Lengkok Bawah", 5.378205, 100.305557),
    Place(11, "Bukit Gelugor", "Jalan Bunga Cempaka", 5.380691, 100.306334),
    Place(12, "Bukit Gelugor", "Jalan Pekeliling", 5.380520, 100.304239),
    Place(13, "Sungai Dua", "Jalan Sungai Dua", 5.354405, 100.305552),
    Place(14, "Sungai Dua", "Lorong Pegawai", 5.360815, 100.305552),
    Place(15, "Minden Heights", "Cangkat Minden Jalan 15", 5.364795, 100.305552),
    Place(16, "Gelugor", "Lengkok Pemancar", 5.370221, 100.308800),
]
# Trap 1 is the real board. Until it is connected, a stand-in may take its place on the map.
# Each keeps its own data, so they can never mix. The real board comes first.
DEVICES = {1: ["trap-01", "fake-trap-01", "fake-wokwi-01"]}
DEVICES |= {place.number: [f"fake-trap-{place.number:02d}"] for place in PLACES[1:]}
KNOWN = {device for devices in DEVICES.values() for device in devices}


def is_simulated(device_id):
    return device_id.startswith("fake-")


def newest(number, latest_reading):
    """(device, its latest reading) for a place on the map: the one that reported last."""
    found = [(device, latest_reading(device)) for device in DEVICES[number]]
    return max(found, key=lambda pair: pair[1]["received_at"] if pair[1] else "")
