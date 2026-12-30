"""Explicit immutable local source registration and consistent migration archives."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re

from .database import safe_component
from .storage import canonical, private_directory, private_file, write_new_bytes as write_new


def register_source(db,path,*,account,period,kind='Statements',root=None,version_collisions=False,content=None):
    details=db.account(account)
    if kind not in ('Statements','Evidence','Exports'):
        raise ValueError('Source kind must be Statements, Evidence or Exports')
    if kind == 'Statements':
        plan = db.connection.execute('SELECT plan FROM account_plans WHERE account_id=?', (account,)).fetchone()
        if plan and plan[0] == 'CASH_ON_HAND':
            raise ValueError('Cash on hand has no statements')
    if not re.fullmatch(r'\d{4}-(?:0[1-9]|1[0-2])',period):
        raise ValueError('Period must be YYYY-MM')
    path=Path(path)
    content=path.read_bytes() if content is None else content
    if not isinstance(content,bytes):raise ValueError('Source snapshot must be immutable bytes')
    sha=hashlib.sha256(content).hexdigest()
    if not path.name or path.name in ('.','..'): raise ValueError('Source filename required')
    root=Path(root) if root else Path(db.path).parent
    if db.path==':memory:' and root==Path('.'):
        raise ValueError('In-memory source registration requires an explicit archive root')
    root=private_directory(root)
    archive_name=path.name
    destination=root/'Sources'/kind/safe_component(details['institution'])/safe_component(account)/period[:4]/period/archive_name
    with db.atomic():
        old=db.connection.execute('SELECT s.* FROM sources s JOIN source_files f ON f.source_id=s.id WHERE s.account_id=? AND s.kind=? AND s.period=? AND f.filename=?',
                                  (account,kind,period,path.name)).fetchone()
        if old and old['sha256']!=sha and version_collisions:
            archive_name=path.stem+'--'+sha[:16]+path.suffix
            destination=destination.with_name(archive_name)
            old=db.connection.execute('SELECT s.* FROM sources s JOIN source_files f ON f.source_id=s.id WHERE s.account_id=? AND s.kind=? AND s.period=? AND f.filename=?',
                (account,kind,period,archive_name)).fetchone()
        if old is None:
            old=db.connection.execute('SELECT * FROM sources WHERE account_id=? AND kind=? AND period=? AND sha256=?',
                                      (account,kind,period,sha)).fetchone()
        if old:
            if old['sha256']!=sha: raise ValueError('Changed source/filename collision; original archive was not overwritten')
            archived=private_file(old['archive_path'],root=root,create_parents=False)
            if archived.is_symlink() or not archived.is_file() or hashlib.sha256(archived.read_bytes()).hexdigest()!=sha:
                raise ValueError('Registered archive missing or changed')
            # Preserve supplied filenames even when identical bytes reuse a source identity.
            alias=db.connection.execute('SELECT archive_path FROM source_files WHERE source_id=? AND filename=?',(old['id'],archive_name)).fetchone()
            destination=Path(alias[0]) if alias else archived.parent/archive_name
            archive_bytes(destination,content,sha,root=root)
            db.connection.execute('INSERT INTO source_files VALUES(?,?,?) ON CONFLICT DO NOTHING',(old['id'],archive_name,str(destination.absolute())))
            return dict(old)
        archive_bytes(destination,content,sha,root=root)
        cursor=db.connection.execute('INSERT INTO sources(account_id,kind,period,filename,sha256,archive_path,metadata_json) VALUES(?,?,?,?,?,?,?) RETURNING id',
            (account,kind,period,archive_name,sha,str(destination.absolute()),canonical({'original_filename':path.name,'archive_root':str(root),'registered_at':datetime.now(timezone.utc).isoformat(),'size':len(content)})))
        source_id=cursor.fetchone()[0]
        db.connection.execute('INSERT INTO source_files VALUES(?,?,?)',(source_id,archive_name,str(destination.absolute())))
        return dict(db.connection.execute('SELECT * FROM sources WHERE id=?',(source_id,)).fetchone())


def archive_bytes(destination,content,sha,*,root):
    destination=private_file(destination,root=root)
    if destination.exists() or destination.is_symlink():
        if destination.is_symlink() or hashlib.sha256(destination.read_bytes()).hexdigest()!=sha:
            raise ValueError('Archive filename collision; no overwrite')
    else:
        write_new(destination,content,root=root)
    if hashlib.sha256(destination.read_bytes()).hexdigest()!=sha:
        raise ValueError('Archive byte verification failed')
    destination.chmod(0o600)


def migrate_file(db,path,*,account,migration_key='reviewed-ledger',backup_dir=None):
    if db.path==':memory:' and backup_dir is None: raise ValueError('In-memory migration archives require an explicit directory')
    content=Path(path).read_bytes()
    sha=hashlib.sha256(content).hexdigest()
    ledger=json.loads(content)
    directory=Path(backup_dir) if backup_dir else Path(db.path).parent/'Backups'
    # Content-addressed archive: identical retries use the exact same preserved bytes.
    directory=private_directory(directory)
    destination=private_file(directory/('legacy-'+sha+'.json'),root=directory)
    with db.atomic():
        changed=db.migrate(ledger,account=account,migration_key=migration_key,sha256=sha)
        if destination.exists():
            if destination.read_bytes()!=content: raise ValueError('Migration archive collision')
        else:
            write_new(destination,content)
    return {'changed':changed,'legacy_backup':str(destination),'counts':db.status()['counts']}


def registered_source_path(db,source):
    """Validate custody containment and all ancestors before reading stored paths."""
    root=json.loads(source['metadata_json']).get('archive_root',str(Path(db.path).parent))
    return private_file(source['archive_path'],root=root,create_parents=False)
