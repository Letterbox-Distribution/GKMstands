"""Shared SQLite/PostgreSQL storage for booking requests and the admin portal."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import sqlite3
import tempfile

ROOT = Path(__file__).parent

# Public planner still uses Left/Right slot ids. Admin uses the six named positions.
POSITION_MAP = (
    ('top-left', 'Top Upper'),
    ('top-right', 'Top Bottom'),
    ('middle-left', 'Middle Upper'),
    ('middle-right', 'Middle Bottom'),
    ('bottom-left', 'Lower Upper'),
    ('bottom-right', 'Lower Bottom'),
)
SLOT_TO_POSITION = dict(POSITION_MAP)
POSITION_TO_SLOT = {name: slot for slot, name in POSITION_MAP}
POSITION_NAMES = tuple(name for _, name in POSITION_MAP)


class Store:
    """Tiny adapter so the same SQL runs on SQLite (local/tests) and PostgreSQL (production)."""

    def __init__(self, raw, postgres):
        self.raw, self.postgres = raw, postgres

    def execute(self, sql, params=()):
        if self.postgres:
            return self.raw.execute(sql.replace('?', '%s'), params)
        return self.raw.execute(sql, params)

    def insert_id(self, sql, params=()):
        if self.postgres:
            row = self.execute(sql + ' RETURNING id', params).fetchone()
            return row['id']
        return self.execute(sql, params).lastrowid


def booking_db_path(app):
    database_root = Path(tempfile.gettempdir()) / 'goldkey-demo' if os.environ.get('VERCEL') else Path(app.instance_path)
    app.config.setdefault('BOOKING_DB', os.environ.get('GKM_BOOKING_DB', str(database_root / 'booking-requests.sqlite3')))
    app.config.setdefault('DATABASE_URL', os.environ.get('DATABASE_URL', ''))
    return Path(app.config['BOOKING_DB'])


def storage_errors():
    errors = [sqlite3.Error]
    try:
        import psycopg
        errors.append(psycopg.Error)
    except ImportError:
        pass
    return tuple(errors)


def integrity_errors():
    errors = [sqlite3.IntegrityError]
    try:
        import psycopg
        errors.append(psycopg.IntegrityError)
    except ImportError:
        pass
    return tuple(errors)


def _pk(postgres):
    return 'SERIAL PRIMARY KEY' if postgres else 'INTEGER PRIMARY KEY AUTOINCREMENT'


def _blob(postgres):
    return 'BYTEA' if postgres else 'BLOB'


def ensure_schema(store):
    pk, blob = _pk(store.postgres), _blob(store.postgres)
    statements = [
        f'''CREATE TABLE IF NOT EXISTS booking_requests (
            reference TEXT PRIMARY KEY, request_key TEXT UNIQUE NOT NULL,
            created_at TEXT NOT NULL, status TEXT NOT NULL,
            payload TEXT NOT NULL, payload_hash TEXT NOT NULL,
            total_pence INTEGER NOT NULL, artwork_name TEXT,
            artwork_type TEXT, artwork {blob})''',
        f'''CREATE TABLE IF NOT EXISTS users (
            id {pk}, email TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL,
            display_name TEXT NOT NULL, role TEXT NOT NULL,
            commission_rate REAL NOT NULL DEFAULT 0.10,
            active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL)''',
        f'''CREATE TABLE IF NOT EXISTS clients (
            id {pk}, contact_name TEXT NOT NULL, company_name TEXT NOT NULL,
            email TEXT, phone TEXT, notes TEXT,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL)''',
        f'''CREATE TABLE IF NOT EXISTS stands (
            id {pk}, stand_id TEXT UNIQUE NOT NULL, venue_id TEXT UNIQUE,
            name TEXT NOT NULL, location TEXT NOT NULL, city TEXT, area TEXT,
            weekly_cost_pence INTEGER NOT NULL, created_at TEXT NOT NULL)''',
        f'''CREATE TABLE IF NOT EXISTS stand_positions (
            id {pk}, stand_pk INTEGER NOT NULL, position TEXT NOT NULL,
            slot_id TEXT NOT NULL, weekly_pence INTEGER NOT NULL,
            UNIQUE(stand_pk, position), UNIQUE(stand_pk, slot_id))''',
        f'''CREATE TABLE IF NOT EXISTS bookings (
            id {pk}, client_id INTEGER NOT NULL, stand_pk INTEGER NOT NULL,
            stand_id TEXT NOT NULL, position TEXT NOT NULL,
            weekly_pence INTEGER NOT NULL, sales_rep_id INTEGER,
            commission_rate REAL, commission_pence INTEGER,
            request_reference TEXT, created_by INTEGER NOT NULL,
            created_at TEXT NOT NULL, status TEXT NOT NULL, notes TEXT)''',
        f'''CREATE TABLE IF NOT EXISTS booking_weeks (
            id {pk}, booking_id INTEGER NOT NULL, stand_id TEXT NOT NULL,
            position TEXT NOT NULL, iso_year INTEGER NOT NULL, iso_week INTEGER NOT NULL,
            UNIQUE(stand_id, position, iso_year, iso_week))''',
        f'''CREATE TABLE IF NOT EXISTS audit_log (
            id {pk}, created_at TEXT NOT NULL, user_id INTEGER,
            action TEXT NOT NULL, details TEXT)''',
    ]
    for sql in statements:
        store.execute(sql)
    if not store.postgres:
        store.execute('PRAGMA foreign_keys = ON')


def seed_stands(store, venues=None):
    existing = store.execute('SELECT COUNT(*) AS n FROM stands').fetchone()['n']
    if existing:
        return
    if venues is None:
        venues = json.loads((ROOT / 'data/venues.json').read_text(encoding='utf-8'))
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).isoformat()
    for index, venue in enumerate(venues, start=1):
        stand_code = f'GKM{index:03d}'
        facings = {slot['id']: slot for slot in venue.get('facings', [])}
        rates = []
        for slot_id, _position in POSITION_MAP:
            source = facings.get(slot_id) or next(
                (slot for slot in venue.get('facings', []) if slot.get('shelf') == slot_id.split('-')[0]),
                None,
            )
            rates.append(int(source['weekly_pence']) if source else 0)
        weekly = min(rates) if rates else 0
        location = ', '.join(part for part in (venue.get('area'), venue.get('city')) if part)
        stand_pk = store.insert_id(
            '''INSERT INTO stands (stand_id, venue_id, name, location, city, area, weekly_cost_pence, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)''',
            (stand_code, venue['id'], venue['name'], location, venue.get('city'), venue.get('area'), weekly, now),
        )
        for (slot_id, position), pence in zip(POSITION_MAP, rates):
            store.execute(
                '''INSERT INTO stand_positions (stand_pk, position, slot_id, weekly_pence)
                   VALUES (?, ?, ?, ?)''',
                (stand_pk, position, slot_id, pence),
            )


@contextmanager
def connection(app, seed=True):
    booking_db_path(app)
    url = app.config.get('DATABASE_URL')
    if url:
        import psycopg
        from psycopg.rows import dict_row
        options = {}
        if 'sslrootcert' not in url:
            import certifi
            options['sslrootcert'] = certifi.where()
        with psycopg.connect(url, row_factory=dict_row, connect_timeout=10, **options) as raw:
            store = Store(raw, True)
            ensure_schema(store)
            if seed:
                seed_stands(store)
            yield store
        return
    path = Path(app.config['BOOKING_DB'])
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=30)
    db.row_factory = sqlite3.Row
    try:
        store = Store(db, False)
        ensure_schema(store)
        if seed:
            seed_stands(store)
        with db:
            yield store
    finally:
        db.close()


def booked_weeks_for_public(store, weeks):
    """Return booked public planner slots for the given ISO (year, week) pairs."""
    if not weeks:
        return []
    clauses = ' OR '.join(['(bw.iso_year=? AND bw.iso_week=?)'] * len(weeks))
    params = [value for pair in weeks for value in pair]
    rows = store.execute(
        f'''SELECT s.venue_id, p.slot_id, bw.iso_year, bw.iso_week
            FROM booking_weeks bw
            JOIN stands s ON s.stand_id = bw.stand_id
            JOIN stand_positions p ON p.stand_pk = s.id AND p.position = bw.position
            WHERE {clauses}''',
        params,
    )
    return [dict(row) for row in rows]

