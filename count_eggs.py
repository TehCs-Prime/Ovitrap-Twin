"""Count the eggs in one or more photos of the stick.

python count_eggs.py photo.jpg

Saves a picture of every step in data/counted/<photo name>/.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "cloud"))
from app.egg_counter import PhotoProblem, count_photo, read_photo, to_png  # noqa: E402

if len(sys.argv) < 2:
    sys.exit(__doc__)
for file in map(Path, sys.argv[1:]):
    try:
        eggs, steps = count_photo(read_photo(file.read_bytes()))
    except (OSError, PhotoProblem) as error:
        print(f"{file.name}: {error}")
        continue
    folder = ROOT / "data" / "counted" / file.stem
    folder.mkdir(parents=True, exist_ok=True)
    for number, (step, picture) in enumerate(steps.items(), 1):
        (folder / f"{number}_{step}.png").write_bytes(to_png(picture))
    print(f"{file.name}: {eggs} eggs. Steps saved in {folder}")
