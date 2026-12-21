from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
import re
import tempfile

import pytest
from werkzeug.security import generate_password_hash

from app import app
from admin import BookingConflict, create_booking, iso_weeks_from
from database import POSITION_NAMES, connection


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('GKM_DEV_SEED', '1')
    app.config['TESTING'] = True
    app.config['DATABASE_URL'] = ''
    app.config['BOOKING_DB'] = str(tmp_path / 'admin.sqlite3')
    app.config['SECRET_KEY'] = 'test-secret'
    app.secret_key = 'test-secret'
    with connection(app) as db:
        now = '2026-01-01T00:00:00+00:00'
        users = [
            ('super@example.test', 'Super', 'super_admin', 0.10),
            ('simon@example.test', 'Simon', 'admin', 0.10),
            ('katie@example.test', 'Katie', 'sales_rep', 0.10),
            ('matt@example.test', 'Matt', 'sales_rep', 0.15),
        ]
        for email, name, role, rate in users:
            db.execute(
                '''INSERT INTO users (email, password_hash, display_name, role, commission_rate, active, created_at)
                   VALUES (?, ?, ?, ?, ?, 1, ?)''',
                (email, generate_password_hash('test-password'), name, role, rate, now),
            )
        db.execute(
            '''INSERT INTO clients (contact_name, company_name, email, phone, notes, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)''',
            ('Alex Client', 'Company A', 'alex@example.test', '0100', '', now, now),
        )
    return app.test_client()


def csrf(client, path='/admin/login'):
    html = client.get(path).data.decode()
    match = re.search(r'name="csrf_token" value="([^"]+)"', html)
    assert match, html
    return match.group(1)


def login(client, email):
    token = csrf(client)
    response = client.post('/admin/login', data={'email': email, 'password': 'test-password', 'csrf_token': token}, follow_redirects=False)
    assert response.status_code in (302, 303)
    return response


def test_login_and_role_checks(client):
    denied = client.get('/admin/')
    assert denied.status_code == 302
    assert '/admin/login' in denied.headers['Location']

    bad = client.post('/admin/login', data={'email': 'simon@example.test', 'password': 'wrong', 'csrf_token': csrf(client)})
    assert bad.status_code == 401

    login(client, 'katie@example.test')
    home = client.get('/admin/')
    assert home.status_code == 200
    assert b'Sales Rep' in home.data
    assert client.get('/admin/users').status_code == 403
    assert client.get('/admin/requests').status_code == 403
    assert client.get('/admin/availability').status_code == 200

    client.post('/admin/logout', data={'csrf_token': csrf(client, '/admin/')})
    login(client, 'simon@example.test')
    assert client.get('/admin/requests').status_code == 200
    assert client.get('/admin/users').status_code == 403

    client.post('/admin/logout', data={'csrf_token': csrf(client, '/admin/')})
    login(client, 'super@example.test')
    users = client.get('/admin/users')
    assert users.status_code == 200
    assert b'Katie' in users.data


def test_csrf_required_on_login(client):
    response = client.post('/admin/login', data={'email': 'simon@example.test', 'password': 'test-password'})
    assert response.status_code == 400


def test_stands_seed_six_named_positions(client):
    login(client, 'simon@example.test')
    page = client.get('/admin/stands')
    assert page.status_code == 200
    html = page.data.decode()
    assert 'GKM001' in html
    for name in POSITION_NAMES:
        assert name in html
    with connection(app) as db:
        positions = [row['position'] for row in db.execute(
            "SELECT position FROM stand_positions WHERE stand_pk=(SELECT id FROM stands WHERE stand_id='GKM001') ORDER BY id"
        )]
        mapping = {row['slot_id']: row['position'] for row in db.execute(
            "SELECT slot_id, position FROM stand_positions WHERE stand_pk=(SELECT id FROM stands WHERE stand_id='GKM001')"
        )}
    assert positions == list(POSITION_NAMES)
    assert mapping['top-left'] == 'Top Upper'
    assert mapping['bottom-right'] == 'Lower Bottom'


def test_booking_creation_and_other_positions_stay_available(client):
    login(client, 'simon@example.test')
    token = csrf(client, '/admin/bookings/new')
    with connection(app) as db:
        client_id = db.execute("SELECT id FROM clients WHERE company_name='Company A'").fetchone()['id']
    response = client.post('/admin/bookings/new', data={
        'csrf_token': token, 'client_id': client_id, 'stand_id': 'GKM001',
        'position': 'Top Upper', 'iso_year': '2026', 'weeks': '18, 19',
    }, follow_redirects=True)
    assert response.status_code == 200
    assert b'Top Upper' in response.data
    availability = client.get('/admin/availability?iso_year=2026&week=18&stand=GKM001')
    html = availability.data.decode()
    assert 'Top Upper' in html and 'Booked' in html
    week = client.get('/admin/availability?iso_year=2026&week=18&stand=GKM001&position=Top+Bottom')
    assert b'Available' in week.data
    later = client.get('/admin/availability?iso_year=2026&week=20&stand=GKM001&position=Top+Upper')
    assert b'Available' in later.data


def test_double_booking_is_rejected_and_books_nothing(client):
    login(client, 'simon@example.test')
    with connection(app) as db:
        client_id = db.execute("SELECT id FROM clients WHERE company_name='Company A'").fetchone()['id']
        user = dict(db.execute("SELECT * FROM users WHERE email='simon@example.test'").fetchone())
        create_booking(db, client_id=client_id, stand_code='GKM001', position='Top Upper',
                       weeks=[(2026, 18), (2026, 19)], user=user)
        with pytest.raises(BookingConflict):
            create_booking(db, client_id=client_id, stand_code='GKM001', position='Top Upper',
                           weeks=[(2026, 19), (2026, 20)], user=user)
        weeks = [tuple(row) for row in db.execute(
            "SELECT iso_year, iso_week FROM booking_weeks WHERE stand_id='GKM001' AND position='Top Upper' ORDER BY iso_week"
        )]
        bookings = db.execute('SELECT COUNT(*) AS n FROM bookings').fetchone()['n']
    assert weeks == [(2026, 18), (2026, 19)]
    assert bookings == 1

    token = csrf(client, '/admin/bookings/new')
    response = client.post('/admin/bookings/new', data={
        'csrf_token': token, 'client_id': client_id, 'stand_id': 'GKM001',
        'position': 'Top Upper', 'iso_year': '2026', 'weeks': '19',
    })
    assert response.status_code == 200
    assert b'already booked' in response.data
    with connection(app) as db:
        assert db.execute('SELECT COUNT(*) AS n FROM bookings').fetchone()['n'] == 1
        assert db.execute(
            "SELECT COUNT(*) AS n FROM booking_weeks WHERE iso_week=20"
        ).fetchone()['n'] == 0


def test_concurrent_double_booking_allows_only_one(client):
    with connection(app) as db:
        client_id = db.execute("SELECT id FROM clients WHERE company_name='Company A'").fetchone()['id']
        user = dict(db.execute("SELECT * FROM users WHERE email='simon@example.test'").fetchone())

    def attempt():
        try:
            with connection(app) as db:
                create_booking(db, client_id=client_id, stand_code='GKM002', position='Middle Upper',
                               weeks=[(2026, 22)], user=user)
            return 'ok'
        except BookingConflict:
            return 'conflict'

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: attempt(), range(2)))
    assert sorted(results) == ['conflict', 'ok']
    with connection(app) as db:
        assert db.execute(
            "SELECT COUNT(*) AS n FROM booking_weeks WHERE stand_id='GKM002' AND position='Middle Upper'"
        ).fetchone()['n'] == 1


def test_iso_week_year_boundary(client):
    # 29 Dec 2025 is still ISO week 1 of 2026; 1 Jan 2027 is ISO week 53 of 2026.
    assert date(2025, 12, 29).isocalendar()[:2] == (2026, 1)
    assert date(2027, 1, 1).isocalendar()[:2] == (2026, 53)
    weeks = iso_weeks_from(2026, 53, 2)
    assert weeks == [(2026, 53), (2027, 1)]
    login(client, 'simon@example.test')
    with connection(app) as db:
        client_id = db.execute("SELECT id FROM clients WHERE company_name='Company A'").fetchone()['id']
        user = dict(db.execute("SELECT * FROM users WHERE email='simon@example.test'").fetchone())
        create_booking(db, client_id=client_id, stand_code='GKM001', position='Lower Bottom',
                       weeks=weeks, user=user)
    booked = client.get('/admin/availability?iso_year=2026&week=53&stand=GKM001&position=Lower+Bottom')
    next_year = client.get('/admin/availability?iso_year=2027&week=1&stand=GKM001&position=Lower+Bottom')
    assert b'Booked' in booked.data
    assert b'Booked' in next_year.data
    other = client.get('/admin/availability?iso_year=2026&week=52&stand=GKM001&position=Lower+Bottom')
    assert b'Available' in other.data


def test_availability_filters(client):
    login(client, 'simon@example.test')
    london = client.get('/admin/availability?iso_year=2026&week=10&location=London')
    html = london.data.decode()
    table = html.split('<tbody>', 1)[1]
    assert 'Bloomsbury Exchange' in table
    assert 'Colmore Collective' not in table
    stand = client.get('/admin/availability?iso_year=2026&week=10&stand=GKM001&position=Top+Upper')
    rows = stand.data.decode()
    assert rows.count('GKM001') >= 1
    assert 'Top Upper' in rows
    month = client.get('/admin/availability?month=2026-05&stand=GKM001&position=Middle+Bottom')
    assert b'2026-W' in month.data
    ranged = client.get('/admin/availability?date_from=2026-04-27&date_to=2026-05-10&stand=GKM001')
    assert ranged.status_code == 200
    sorted_page = client.get('/admin/availability?iso_year=2026&week=10&sort=location&dir=desc')
    assert sorted_page.status_code == 200


def test_rep_sees_only_own_commission(client):
    with connection(app) as db:
        client_id = db.execute("SELECT id FROM clients WHERE company_name='Company A'").fetchone()['id']
        katie = dict(db.execute("SELECT * FROM users WHERE email='katie@example.test'").fetchone())
        matt = dict(db.execute("SELECT * FROM users WHERE email='matt@example.test'").fetchone())
        create_booking(db, client_id=client_id, stand_code='GKM001', position='Top Upper',
                       weeks=[(2026, 18)], user=katie)
        create_booking(db, client_id=client_id, stand_code='GKM001', position='Top Bottom',
                       weeks=[(2026, 18)], user=matt)
        katie_booking = db.execute("SELECT id, commission_pence, weekly_pence FROM bookings WHERE sales_rep_id=?", (katie['id'],)).fetchone()
        matt_booking = db.execute("SELECT id FROM bookings WHERE sales_rep_id=?", (matt['id'],)).fetchone()
    assert katie_booking['commission_pence'] == int(round(katie_booking['weekly_pence'] * 0.10))

    login(client, 'katie@example.test')
    own = client.get('/admin/bookings')
    assert b'Top Upper' in own.data
    assert b'Top Bottom' not in own.data
    commission = client.get('/admin/commissions')
    assert b'Katie' in commission.data or b'Company A' in commission.data
    assert client.get(f'/admin/bookings/{matt_booking["id"]}').status_code == 403
    assert client.get(f'/admin/bookings/{katie_booking["id"]}').status_code == 200

    client.post('/admin/logout', data={'csrf_token': csrf(client, '/admin/')})
    login(client, 'simon@example.test')
    all_bookings = client.get('/admin/bookings')
    assert b'Top Upper' in all_bookings.data and b'Top Bottom' in all_bookings.data
    admin_commission = client.get('/admin/commissions')
    assert b'Katie' in admin_commission.data and b'Matt' in admin_commission.data


def test_public_request_can_be_converted(client):
    import json, uuid
    plan = client.get('/plan').data.decode()
    token = re.search(r'name="booking-token" content="([^"]+)"', plan)[1]
    payload = {
        'request_key': str(uuid.uuid4()), 'name': 'Jamie Request', 'email': 'jamie@example.test',
        'company': 'Company A', 'campaign': 'travel', 'consent': True, 'weeks': 2,
        'start': '2027-01-04', 'placements': [{'venue_id': 'ldn-01', 'slot_id': 'top-left'}],
    }
    created = client.post('/api/booking-requests', data={'request': json.dumps(payload)},
                          headers={'X-Booking-Token': token})
    assert created.status_code == 201
    reference = created.json['reference']
    login(client, 'simon@example.test')
    listing = client.get('/admin/requests')
    assert reference.encode() in listing.data
    detail = client.get(f'/admin/requests/{reference}')
    assert b'Top Upper' in detail.data
    convert = client.post(f'/admin/requests/{reference}', data={
        'csrf_token': csrf(client, f'/admin/requests/{reference}'),
        'iso_year': '2027', 'weeks': '2027-W01, 2027-W02',
    }, follow_redirects=True)
    assert convert.status_code == 200
    with connection(app) as db:
        status = db.execute('SELECT status FROM booking_requests WHERE reference=?', (reference,)).fetchone()['status']
        booked = db.execute(
            "SELECT position FROM booking_weeks WHERE stand_id='GKM001' AND iso_year=2027 AND iso_week=1"
        ).fetchone()
    assert status == 'converted'
    assert booked['position'] == 'Top Upper'


def test_public_availability_and_key_pages_render(client):
    login(client, 'simon@example.test')
    with connection(app) as db:
        client_id = db.execute("SELECT id FROM clients WHERE company_name='Company A'").fetchone()['id']
        user = dict(db.execute("SELECT * FROM users WHERE email='simon@example.test'").fetchone())
        create_booking(db, client_id=client_id, stand_code='GKM001', position='Top Upper',
                       weeks=[(2026, 18)], user=user)
    public = client.get('/api/availability?start=2026-04-27&weeks=1')
    assert public.status_code == 200
    slots = {(item['venue_id'], item['slot_id']) for item in public.json['booked']}
    assert ('ldn-01', 'top-left') in slots
    for path in ('/admin/', '/admin/availability', '/admin/stands', '/admin/clients',
                 '/admin/bookings', '/admin/bookings/new', '/admin/commissions', '/admin/requests',
                 '/admin/stands/GKM001', '/'):
        response = client.get(path)
        assert response.status_code == 200, path
    client.post('/admin/logout', data={'csrf_token': csrf(client, '/admin/')})
    assert client.get('/admin/login').status_code == 200
