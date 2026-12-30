"""Private JSON storage and deterministic identifiers."""
import hashlib
import json
import os
from pathlib import Path
import tempfile


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def private_directory(path, *, root=None, create=True):
    """Create private components individually; reject existing ancestor symlinks.

    Existing directories, including unrelated ancestors, are never chmodded.
    This checks ordinary pre-existing/repointed paths, not hostile concurrent swaps.
    """
    path = Path(os.path.abspath(Path(path).expanduser()))
    if root is not None:
        root = Path(os.path.abspath(Path(root).expanduser()))
        if not path.is_relative_to(root):
            raise ValueError("Private path is outside its intended root")
    current = Path(path.anchor)
    for part in path.parts[1:]:
        current /= part
        if current.is_symlink():
            raise ValueError("Symlink in private directory path")
        if not current.exists():
            if not create:
                raise ValueError("Private directory is missing")
            try:
                current.mkdir(mode=0o700)
            except FileExistsError:
                pass
            else:
                current.chmod(0o700)
        if current.is_symlink() or not current.is_dir():
            raise ValueError("Private path requires real directories, not symlinks")
    return path


def private_file(path, *, root=None, create_parents=True):
    path = Path(os.path.abspath(Path(path).expanduser()))
    private_directory(path.parent, root=root, create=create_parents)
    if path.is_symlink():
        raise ValueError("Private file cannot be a symlink")
    if path.exists() and not path.is_file():
        raise ValueError("Private path must be a regular file")
    return path


def write_json(path, value):
    path = private_file(path)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".finance-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def prompt(name, directory=None):
    root = Path(directory) if directory else Path(__file__).resolve().parents[2] / "prompts"
    return read_json(root / f"{name}.json")


def write_new_bytes(path, content, *, root=None):
    """Atomically publish a mode-0600 file, refusing existing paths and symlinks."""
    path = private_file(path, root=root)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".monthly-")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.link(temporary, path)
    finally:
        os.unlink(temporary)
