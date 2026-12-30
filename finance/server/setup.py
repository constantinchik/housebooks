"""First start of a ready-made install (install/compose.yaml): make the folders and secrets that are missing.

Runs as root in a container of its own before the others, at every start. It never changes an existing secret: Postgres
keeps the passwords it was first started with. Each part gets a folder with only the secrets it needs.
"""
import os
from pathlib import Path
import secrets
import sys

FOLDERS = ('Sources', 'Uploads', 'AccountImages', 'account-images', 'Backups')
# name: the parts that get it. `owner` is for restoring a backup.
SECRETS = {
    'finance_db_owner_password': ('db', 'owner'),
    'finance_db_api_password': ('db', 'api'),
    'finance_db_web_password': ('db', 'web'),
    'finance_api_token': ('api', 'web'),
    'finance_ai_token': ('api', 'ai'),
    'finance_secrets_key': ('api',),
}
ROLES = Path(__file__).resolve().parents[2] / 'deploy' / 'postgres-init.sql'
ROLES_IN_IMAGE = Path('/app/deploy/postgres-init.sql')


class SetupError(Exception):
    pass


def check_kept(mounts, folder='/data'):
    """Docker Desktop gives a folder it can't reach as an empty one in memory, without an error, and /tmp is in memory on
    many Linux systems: everything in it would be gone at the next restart. `mounts` is the text of /proc/mounts."""
    kinds = [fields[2] for line in mounts.splitlines() if (fields := line.split())[1:2] == [folder]]
    if kinds[-1:] in (['tmpfs'], ['ramfs'], []):
        raise SetupError("Docker would keep the files in this folder in memory only, and lose them. Move compose.yaml to a folder in your home folder "
                         'and start again there, or on a Mac share this one in Docker Desktop under Settings > Resources > File sharing.')


def _write(path, text):
    partial = path.with_name(path.name + '.partial')  # a start that was cut off leaves no half-written password
    partial.unlink(missing_ok=True)
    with os.fdopen(os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as file:
        file.write(text)
    os.replace(partial, path)


def prepare(data, database, uid, gid, roles):
    """Returns the names of the secrets it made."""
    started = (database / 'pgdata' / 'PG_VERSION').exists()
    parts = sorted({part for users in SECRETS.values() for part in users})
    values, made = {}, []
    for name, users in SECRETS.items():
        found = {path.read_text().strip() for part in users if (path := data / 'secrets' / part / name).is_file()} - {''}
        if len(found) > 1:
            raise SetupError(f'data/secrets has different copies of {name}. Put the original back in each folder.')
        if not found and started:
            raise SetupError(f'{name} is missing from data/secrets, but there is already a ledger that uses it. Put data/secrets back from a copy. '
                             'Without one you need a ledger backup; docs/deployment.md, "Restore a backup", explains how.')
        if not found:
            made.append(name)
        values[name] = found.pop() if found else secrets.token_urlsafe(48)
    for folder in [data / 'secrets', *(data / 'secrets' / part for part in parts), data / 'files', *(data / 'files' / name for name in FOLDERS)]:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    for name, users in SECRETS.items():
        for part in users:
            path = data / 'secrets' / part / name
            if not path.is_file() or not path.read_text().strip():
                _write(path, values[name] + '\n')
    _write(data / 'secrets' / 'db' / 'roles.sql', roles.read_text())
    if (data.stat().st_uid, data.stat().st_gid) != (uid, gid):  # Docker on Linux made it, as root
        os.chown(data, uid, gid)
    _own(data / 'secrets', uid, gid, private=True)
    # Docker makes missing folders as root; after HOUSEBOOKS_UID changed, everything moves to the new owner.
    _own(data / 'files', uid, gid)
    return made


def _own(root, uid, gid, private=False):
    for folder, _, files in os.walk(root):  # doesn't follow links
        for path in [Path(folder), *(Path(folder) / name for name in files)]:
            state = path.lstat()
            if (state.st_uid, state.st_gid) != (uid, gid):
                os.chown(path, uid, gid, follow_symlinks=False)
            if private and not path.is_symlink():
                path.chmod(0o700 if path.is_dir() else 0o600)
    for name in FOLDERS if not private else ():
        (root / name).chmod(0o700)


def main():
    try:
        check_kept(Path('/proc/mounts').read_text())
        uid, gid = (int(os.environ.get(name) or 1000) for name in ('HOUSEBOOKS_UID', 'HOUSEBOOKS_GID'))
        made = prepare(Path('/data'), Path('/database'), uid, gid, ROLES_IN_IMAGE if ROLES_IN_IMAGE.exists() else ROLES)
    except (SetupError, OSError, ValueError) as error:
        sys.exit(f'[setup] {error}')
    print('[setup] made the passwords and folders for a new install' if len(made) == len(SECRETS)
          else f'[setup] made {", ".join(made)}' if made else '[setup] everything is in place', flush=True)


if __name__ == '__main__':
    main()
