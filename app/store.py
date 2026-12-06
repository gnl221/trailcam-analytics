"""Read-only photo inventory. One scanner process; SQLite on local appdata."""
import hashlib
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from PIL import Image

SUFFIXES = {'.jpg', '.jpeg', '.png', '.webp'}

@contextmanager
def connect(db):
    con = sqlite3.connect(db, timeout=30)
    con.row_factory = sqlite3.Row
    try:
        with con:
            yield con
    finally:
        con.close()

def init(db):
    Path(db).parent.mkdir(parents=True, exist_ok=True)
    with connect(db) as con:
        con.execute('PRAGMA journal_mode=WAL')
        con.executescript('''CREATE TABLE IF NOT EXISTS images (
          id INTEGER PRIMARY KEY, path TEXT UNIQUE NOT NULL, camera TEXT NOT NULL,
          sha256 TEXT NOT NULL, size INTEGER NOT NULL, mtime_ns INTEGER NOT NULL,
          captured_local TEXT, time_source TEXT, duplicate_of INTEGER,
          label TEXT, excluded INTEGER NOT NULL DEFAULT 0, notes TEXT NOT NULL DEFAULT '',
          FOREIGN KEY(duplicate_of) REFERENCES images(id));
          CREATE INDEX IF NOT EXISTS image_hash ON images(sha256);
          CREATE INDEX IF NOT EXISTS image_camera ON images(camera);''')
        # Additive migration from v0.1; existing reviews remain intact.
        columns = {r['name'] for r in con.execute('PRAGMA table_info(images)')}
        for name, definition in {
            'ai_state': "TEXT NOT NULL DEFAULT 'pending'", 'ai_label': 'TEXT',
            'ai_score': 'REAL', 'ai_prediction': 'TEXT', 'ai_model': 'TEXT',
            'ai_json': 'TEXT', 'ai_error': 'TEXT',
        }.items():
            if name not in columns:
                con.execute(f'ALTER TABLE images ADD COLUMN {name} {definition}')


def capture_time(path):
    with Image.open(path) as im:
        exif = im.getexif()
        nested = exif.get_ifd(34665) if 34665 in exif else {}
        value = nested.get(36867) or exif.get(36867) or exif.get(306)
        im.verify()
    if value:
        try:
            return datetime.strptime(str(value), '%Y:%m:%d %H:%M:%S').isoformat(), 'EXIF'
        except ValueError:
            pass
    return None, None  # File modification is not capture time.

def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()

def scan(root, db, min_age=10):
    root = Path(root).resolve()
    if not root.is_dir():
        raise FileNotFoundError(root)
    counts = {'added': 0, 'unchanged': 0, 'deferred': 0, 'changed': 0, 'errors': 0}
    with connect(db) as con:
        for path in root.rglob('*'):
            if path.suffix.lower() not in SUFFIXES or path.is_symlink() or not path.is_file():
                continue
            try:
                rel = path.relative_to(root)
                if not path.resolve().is_relative_to(root):
                    continue
                before = path.stat()
                if time.time() - before.st_mtime < min_age:
                    counts['deferred'] += 1
                    continue
                old = con.execute('SELECT size, mtime_ns FROM images WHERE path=?', (rel.as_posix(),)).fetchone()
                if old:
                    key = 'unchanged' if (old['size'], old['mtime_ns']) == (before.st_size, before.st_mtime_ns) else 'changed'
                    counts[key] += 1
                    continue  # Preserve review data; overwritten paths need manual reconciliation in v0.1.
                captured, source = capture_time(path)
                sha = digest(path)
                after = path.stat()
                if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                    counts['deferred'] += 1
                    continue
                dup = con.execute('SELECT id FROM images WHERE sha256=? ORDER BY id LIMIT 1', (sha,)).fetchone()
                camera = rel.parts[0] if len(rel.parts) > 1 else 'Unassigned'
                con.execute('''INSERT INTO images(path,camera,sha256,size,mtime_ns,captured_local,time_source,duplicate_of)
                    VALUES (?,?,?,?,?,?,?,?)''', (rel.as_posix(),camera,sha,after.st_size,after.st_mtime_ns,captured,source,dup['id'] if dup else None))
                con.commit()
                counts['added'] += 1
            except (OSError, ValueError, SyntaxError):
                counts['errors'] += 1
    return counts
