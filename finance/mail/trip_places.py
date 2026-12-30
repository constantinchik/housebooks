"""Recognize trip destinations in bookings and statement text.

Which places matter is personal, so they live outside the repository, in `trip-places.json` in
the private folder ($FINANCE_PRIVATE_DIR). Patterns match text already folded by `place_key`:

    {"aliases": {"City": "station one|airport one(?: .+)?"},
     "clues": {"city": "\\\\b(?:local transit|museum)\\\\b"}}

`aliases` name the city for a booking's station or airport (the whole text must match). `clues`
are strong hints in merchant names when a statement omits the city. Without the file, a
destination is only recognized by its own name.
"""
from functools import lru_cache
import json
import os
from pathlib import Path
import re
from unicodedata import normalize


def place_key(value):
    folded = normalize("NFKD", value.casefold()).encode("ascii", "ignore").decode()
    return " ".join(re.findall(r"[a-z0-9]+", folded))


@lru_cache(maxsize=4)
def _read(path, _modified):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return data.get("aliases", {}), {place_key(city): pattern for city, pattern in data.get("clues", {}).items()}


def _places():
    root = os.environ.get("FINANCE_PRIVATE_DIR", "").strip()
    path = Path(root) / "trip-places.json"
    if not root or not path.is_file():
        return {}, {}
    return _read(str(path), path.stat().st_mtime_ns)


def has_clues(place):
    return place_key(place) in _places()[1]


def trip_city(destination):
    key = place_key(destination)
    return next((city for city, pattern in _places()[0].items() if re.fullmatch(pattern, key)), destination)


def mentions_place(description, destination):
    key = place_key(destination)
    if len(key) < 4:
        return False
    # Card statements usually put the city at the end. The clues cover recognizable
    # hubs or merchants embedded in other formats.
    text = place_key(description)
    clue = _places()[1].get(key)
    return text == key or text.endswith(" " + key) or bool(clue and re.search(clue, text))
