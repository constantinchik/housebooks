"""A photo of the destination for groups made from a booking.

Which places matter is personal, so the pictures live outside the repository, in `PlacePhotos/` in the private
folder ($FINANCE_PRIVATE_DIR). Nothing is looked up online. `index.json` there says which belong to a place:

    {"lisbon": [{"file": "lisbon.webp", "source": "https://commons.wikimedia.org/wiki/File:..."}]}

Keys are `place_key` names; pictures are 192x128, twice their size on screen. A place that isn't there gets no
photo and shows its emoji.
"""
import hashlib
import json
from pathlib import Path

from finance.ledger.storage import private_file
from .trip_places import place_key, trip_city


def photo_for(root, destination, used=()):
    """(bytes, source page) for a destination, or None. `used` are photos the person's groups already show, so
    a second trip to a city gets another picture where there is one."""
    folder = Path(root) / 'PlacePhotos'
    if not (folder / 'index.json').is_file():
        return None
    index = json.loads((folder / 'index.json').read_text(encoding='utf-8'))
    loaded = [(private_file(folder / photo['file'], root=root, create_parents=False).read_bytes(), photo.get('source'))
              for photo in _photos(index, destination)]
    seen = {name.split('.')[0] for name in used}
    fresh = (item for item in loaded if hashlib.sha256(item[0]).hexdigest() not in seen)
    return next(fresh, loaded[0] if loaded else None)


def _photos(index, destination):
    """Pictures of the longest known place named in the text: "New York Newark" is New York, not York."""
    for name in (trip_city(destination), destination):
        words = place_key(name).split()
        for length in range(len(words), 0, -1):
            for start in range(len(words) - length + 1):
                if found := index.get(' '.join(words[start:start + length])):
                    return found
    return []
