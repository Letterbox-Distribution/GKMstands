"""Admin portal: login, inventory, bookings, commissions and request conversion."""
from datetime import date, datetime, timedelta, timezone
from functools import wraps
import os
import re
import secrets

import click
from flask import (
    Blueprint, abort, current_app, flash, redirect, render_template, request,
    session, url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from database import (
    POSITION_NAMES, POSITION_TO_SLOT, SLOT_TO_POSITION, connection, integrity_errors,
)

bp = Blueprint('admin', __name__, url_prefix='/admin')

ROLES = ('super_admin', 'admin', 'sales_rep')
ROLE_LABELS = {'super_admin': 'Super Admin', 'admin': 'Admin', 'sales_rep': 'Sales Rep'}
ADMIN_ROLES = ('super_admin', 'admin')
DEFAULT_COMMISSION = 0.10
EMAIL_RE = re.compile(r'[^\s@]+@[^\s@]+\.[^\s@]+')


def utcnow():
    return datetime.now(timezone.utc).isoformat()


def row_dict(row):
    return dict(row) if row is not None else None


def csrf_token():
    token = session.get('csrf_token')
    if not token:
        token = secrets.token_hex(32)
        session['csrf_token'] = token
    return token


def require_csrf():
    sent = request.form.get('csrf_token', '')
    expected = session.get('csrf_token', '')
    if not sent or not expected or not secrets.compare_digest(sent, expected):
        abort(400, description='This form expired. Please refresh the page and try again.')


def current_user():
    user_id = session.get('user_id')
    if not user_id:
        return None
    with connection(current_app) as db:
        user = db.execute('SELECT * FROM users WHERE id=? AND active=1', (user_id,)).fetchone()
    return row_dict(user)


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        user = current_user()
        if not user:
            return redirect(url_for('admin.login', next=request.path))
        request.admin_user = user
        return view(*args, **kwargs)
    return wrapped


def roles_required(*roles):
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            if request.admin_user['role'] not in roles:
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorator


def audit(db, user_id, action, details=''):
    db.execute(
        'INSERT INTO audit_log (created_at, user_id, action, details) VALUES (?, ?, ?, ?)',
        (utcnow(), user_id, action, details),
    )


def iso_pair(value):
    iso = value.isocalendar()
    return iso.year, iso.week


def iso_weeks_from(iso_year, iso_week, count):
    start = date.fromisocalendar(int(iso_year), int(iso_week), 1)
    weeks = []
    for offset in range(count):
        weeks.append(iso_pair(start + timedelta(weeks=offset)))
    return weeks


def iso_weeks_between(start, end):
    if end < start:
        start, end = end, start
    weeks, seen = [], set()
    cursor = start
    while cursor <= end:
        key = iso_pair(cursor)
        if key not in seen:
            seen.add(key)
            weeks.append(key)
        cursor += timedelta(days=1)
    return weeks


def weeks_for_month(year, month):
    start = date(year, month, 1)
    if month == 12:
        end = date(year + 1, 1, 1) - timedelta(days=1)
    else:
        end = date(year, month + 1, 1) - timedelta(days=1)
    return iso_weeks_between(start, end)


def parse_week_list(raw, iso_year):
    weeks = []
    for part in re.split(r'[,\s]+', (raw or '').strip()):
        if not part:
            continue
        labelled = re.fullmatch(r'(\d{4})-W(\d{1,2})', part, flags=re.I)
        if labelled:
            year, week = int(labelled.group(1)), int(labelled.group(2))
        elif part.isdigit():
            year, week = int(iso_year), int(part)
        else:
            raise ValueError('Enter ISO weeks as 18, 19 or 2026-W18.')
        if not 1 <= week <= 53:
            raise ValueError('Enter ISO weeks as numbers from 1 to 53, for example 18, 19.')
        date.fromisocalendar(year, week, 1)
        weeks.append((year, week))
    if not weeks:
        raise ValueError('Choose at least one week.')
    unique, seen = [], set()
    for item in weeks:
        if item not in seen:
            seen.add(item)
            unique.append(item)
    return unique


def money(pence):
    return f'£{pence / 100:,.2f}'


def availability_rows(db, filters):
    weeks = filters['weeks']
    params = []
    sql = '''SELECT s.stand_id, s.name AS stand_name, s.location, s.city, p.position,
                    p.weekly_pence, w.iso_year, w.iso_week,
                    CASE WHEN bw.id IS NULL THEN 'Available' ELSE 'Booked' END AS availability
             FROM stands s
             JOIN stand_positions p ON p.stand_pk = s.id
             JOIN ({week_values}) AS w ON 1=1
             LEFT JOIN booking_weeks bw
               ON bw.stand_id = s.stand_id AND bw.position = p.position
              AND bw.iso_year = w.iso_year AND bw.iso_week = w.iso_week
             WHERE 1=1'''
    week_select = ' UNION ALL '.join(
        ['SELECT ? AS iso_year, ? AS iso_week'] + ['SELECT ?, ?'] * (len(weeks) - 1)
    ) if weeks else 'SELECT NULL AS iso_year, NULL AS iso_week WHERE 0'
    for year, week in weeks:
        params.extend([year, week])
    sql = sql.format(week_values=week_select)
    if filters.get('location'):
        sql += ' AND (s.location = ? OR s.city = ?)'
        params.extend([filters['location'], filters['location']])
    if filters.get('stand'):
        sql += ' AND s.stand_id = ?'
        params.append(filters['stand'])
    if filters.get('position'):
        sql += ' AND p.position = ?'
        params.append(filters['position'])
    if filters.get('availability') in ('Available', 'Booked'):
        sql += ' AND (CASE WHEN bw.id IS NULL THEN \'Available\' ELSE \'Booked\' END) = ?'
        params.append(filters['availability'])
    sort = filters.get('sort') or 'stand_id'
    direction = 'DESC' if filters.get('dir') == 'desc' else 'ASC'
    allowed = {
        'stand_id': 's.stand_id', 'stand_name': 's.name', 'location': 's.location',
        'position': 'p.position', 'weekly_pence': 'p.weekly_pence',
        'availability': 'availability', 'iso_week': 'w.iso_week', 'iso_year': 'w.iso_year',
    }
    sql += f' ORDER BY {allowed.get(sort, "s.stand_id")} {direction}, s.stand_id, p.position, w.iso_year, w.iso_week'
    return [row_dict(row) for row in db.execute(sql, params)]


def booked_public_slots(db, weeks):
    if not weeks:
        return []
    clauses = ' OR '.join(['(bw.iso_year=? AND bw.iso_week=?)'] * len(weeks))
    params = [value for pair in weeks for value in pair]
    rows = db.execute(
        f'''SELECT s.venue_id, p.slot_id, bw.iso_year, bw.iso_week
            FROM booking_weeks bw
            JOIN stands s ON s.stand_id = bw.stand_id
            JOIN stand_positions p ON p.stand_pk = s.id AND p.position = bw.position
            WHERE {clauses}''',
        params,
    )
    return [row_dict(row) for row in rows]


class BookingConflict(ValueError):
    pass


def create_booking(db, *, client_id, stand_code, position, weeks, user, sales_rep_id=None,
                   request_reference=None, notes=''):
    if position not in POSITION_NAMES:
        raise ValueError('Choose one of the six stand positions.')
    stand = db.execute('SELECT * FROM stands WHERE stand_id=?', (stand_code,)).fetchone()
    if not stand:
        raise ValueError('That stand was not found.')
    slot = db.execute(
        'SELECT * FROM stand_positions WHERE stand_pk=? AND position=?',
        (stand['id'], position),
    ).fetchone()
    if not slot:
        raise ValueError('That position is not offered on this stand.')
    client = db.execute('SELECT * FROM clients WHERE id=?', (client_id,)).fetchone()
    if not client:
        raise ValueError('Choose a client record.')
    if not weeks:
        raise ValueError('Choose at least one week.')
    for iso_year, iso_week in weeks:
        date.fromisocalendar(int(iso_year), int(iso_week), 1)

    rep_id = sales_rep_id
    rate = None
    commission = None
    if user['role'] == 'sales_rep':
        rep_id = user['id']
    if rep_id:
        rep = db.execute('SELECT * FROM users WHERE id=? AND role=? AND active=1', (rep_id, 'sales_rep')).fetchone()
        if not rep:
            raise ValueError('Choose a valid sales representative.')
        rate = float(rep['commission_rate'] if rep['commission_rate'] is not None else DEFAULT_COMMISSION)
        commission = int(round(slot['weekly_pence'] * len(weeks) * rate))

    db.execute('SAVEPOINT booking_insert')
    try:
        booking_id = db.insert_id(
            '''INSERT INTO bookings (client_id, stand_pk, stand_id, position, weekly_pence,
                   sales_rep_id, commission_rate, commission_pence, request_reference,
                   created_by, created_at, status, notes)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
            (client_id, stand['id'], stand['stand_id'], position, slot['weekly_pence'],
             rep_id, rate, commission, request_reference, user['id'], utcnow(), 'confirmed', notes),
        )
        for iso_year, iso_week in weeks:
            db.execute(
                '''INSERT INTO booking_weeks (booking_id, stand_id, position, iso_year, iso_week)
                   VALUES (?, ?, ?, ?, ?)''',
                (booking_id, stand['stand_id'], position, iso_year, iso_week),
            )
        db.execute('RELEASE SAVEPOINT booking_insert')
    except integrity_errors() as error:
        db.execute('ROLLBACK TO SAVEPOINT booking_insert')
        raise BookingConflict(
            'That stand position is already booked for one or more of the selected weeks. Nothing was booked.'
        ) from error
    audit(db, user['id'], 'booking.create', f'{stand["stand_id"]} {position} client={client_id}')
    return booking_id


def weeks_from_request_payload(payload):
    start = payload.get('start') or ''
    count = int(payload.get('weeks') or 1)
    if start:
        begin = date.fromisoformat(start)
    else:
        begin = date.today()
    year, week = iso_pair(begin)
    return iso_weeks_from(year, week, count)


@bp.app_context_processor
def inject_admin():
    return {
        'csrf_token': csrf_token,
        'role_labels': ROLE_LABELS,
        'position_names': POSITION_NAMES,
        'money': money,
        'admin_user': getattr(request, 'admin_user', None) or (current_user() if session.get('user_id') else None),
    }


@bp.before_request
def protect_post():
    if request.method == 'POST':
        require_csrf()


@bp.get('/login')
def login():
    if current_user():
        return redirect(url_for('admin.dashboard'))
    return render_template('admin/login.html')


@bp.post('/login')
def login_post():
    email = (request.form.get('email') or '').strip().lower()
    password = request.form.get('password') or ''
    with connection(current_app) as db:
        user = db.execute('SELECT * FROM users WHERE email=?', (email,)).fetchone()
        if not user or not user['active'] or not check_password_hash(user['password_hash'], password):
            audit(db, user['id'] if user else None, 'login.failed', email)
            flash('Those login details were not recognised.', 'error')
            return render_template('admin/login.html'), 401
        session.clear()
        session['user_id'] = user['id']
        session['csrf_token'] = secrets.token_hex(32)
        audit(db, user['id'], 'login.success', email)
    nxt = request.args.get('next') or url_for('admin.dashboard')
    if not nxt.startswith('/admin'):
        nxt = url_for('admin.dashboard')
    return redirect(nxt)


@bp.post('/logout')
@login_required
def logout():
    user = request.admin_user
    with connection(current_app) as db:
        audit(db, user['id'], 'logout', user['email'])
    session.clear()
    return redirect(url_for('admin.login'))


@bp.get('/')
@login_required
def dashboard():
    user = request.admin_user
    with connection(current_app) as db:
        stats = {
            'stands': db.execute('SELECT COUNT(*) AS n FROM stands').fetchone()['n'],
            'clients': db.execute('SELECT COUNT(*) AS n FROM clients').fetchone()['n'],
            'requests': db.execute("SELECT COUNT(*) AS n FROM booking_requests WHERE status='awaiting_confirmation'").fetchone()['n'],
        }
        if user['role'] == 'sales_rep':
            stats['bookings'] = db.execute('SELECT COUNT(*) AS n FROM bookings WHERE sales_rep_id=?', (user['id'],)).fetchone()['n']
            stats['commission'] = db.execute(
                'SELECT COALESCE(SUM(commission_pence), 0) AS n FROM bookings WHERE sales_rep_id=?',
                (user['id'],),
            ).fetchone()['n']
        else:
            stats['bookings'] = db.execute('SELECT COUNT(*) AS n FROM bookings').fetchone()['n']
            stats['commission'] = db.execute('SELECT COALESCE(SUM(commission_pence), 0) AS n FROM bookings').fetchone()['n']
    return render_template('admin/dashboard.html', stats=stats)


@bp.get('/availability')
@login_required
def availability():
    today = date.today()
    iso_year, iso_week = iso_pair(today)
    filters = {
        'location': request.args.get('location', '').strip(),
        'stand': request.args.get('stand', '').strip(),
        'position': request.args.get('position', '').strip(),
        'availability': request.args.get('availability', '').strip(),
        'sort': request.args.get('sort', 'stand_id'),
        'dir': request.args.get('dir', 'asc'),
        'week': request.args.get('week', '').strip(),
        'month': request.args.get('month', '').strip(),
        'date_from': request.args.get('date_from', '').strip(),
        'date_to': request.args.get('date_to', '').strip(),
        'iso_year': request.args.get('iso_year', str(iso_year)).strip() or str(iso_year),
    }
    try:
        year = int(filters['iso_year'])
        if filters['date_from'] or filters['date_to']:
            start = date.fromisoformat(filters['date_from'] or filters['date_to'])
            end = date.fromisoformat(filters['date_to'] or filters['date_from'])
            weeks = iso_weeks_between(start, end)
        elif filters['month']:
            month_year, month = filters['month'].split('-')
            weeks = weeks_for_month(int(month_year), int(month))
        elif filters['week']:
            weeks = [(year, int(filters['week']))]
            date.fromisocalendar(year, int(filters['week']), 1)
        else:
            weeks = [(iso_year, iso_week)]
            filters['week'] = str(iso_week)
            filters['iso_year'] = str(iso_year)
    except (ValueError, TypeError):
        flash('Check the week, month or date range filters.', 'error')
        weeks = [(iso_year, iso_week)]
    filters['weeks'] = weeks
    with connection(current_app) as db:
        rows = availability_rows(db, filters)
        stands = [row_dict(row) for row in db.execute('SELECT stand_id, name, location, city FROM stands ORDER BY stand_id')]
        locations = sorted({stand['location'] for stand in stands} | {stand['city'] for stand in stands if stand['city']})
    return render_template('admin/availability.html', rows=rows, filters=filters, stands=stands, locations=locations)


@bp.get('/stands')
@login_required
def stands():
    today = date.today()
    iso_year, iso_week = iso_pair(today)
    with connection(current_app) as db:
        records = []
        for stand in db.execute('SELECT * FROM stands ORDER BY stand_id'):
            positions = []
            for slot in db.execute('SELECT * FROM stand_positions WHERE stand_pk=? ORDER BY id', (stand['id'],)):
                booked = db.execute(
                    '''SELECT 1 FROM booking_weeks WHERE stand_id=? AND position=? AND iso_year=? AND iso_week=?''',
                    (stand['stand_id'], slot['position'], iso_year, iso_week),
                ).fetchone()
                positions.append({**row_dict(slot), 'availability': 'Booked' if booked else 'Available'})
            records.append({**row_dict(stand), 'positions': positions})
    return render_template('admin/stands.html', stands=records, iso_year=iso_year, iso_week=iso_week)


@bp.get('/stands/<stand_code>')
@login_required
def stand_detail(stand_code):
    with connection(current_app) as db:
        stand = db.execute('SELECT * FROM stands WHERE stand_id=?', (stand_code,)).fetchone()
        if not stand:
            abort(404)
        positions = [row_dict(row) for row in db.execute(
            'SELECT * FROM stand_positions WHERE stand_pk=? ORDER BY id', (stand['id'],)
        )]
        history = [row_dict(row) for row in db.execute(
            '''SELECT b.*, c.company_name, c.contact_name FROM bookings b
               JOIN clients c ON c.id = b.client_id
               WHERE b.stand_id=? ORDER BY b.created_at DESC''',
            (stand_code,),
        )]
    return render_template('admin/stand_detail.html', stand=row_dict(stand), positions=positions, history=history)


@bp.route('/clients', methods=['GET', 'POST'])
@login_required
def clients():
    user = request.admin_user
    if request.method == 'POST':
        if user['role'] not in ADMIN_ROLES + ('sales_rep',):
            abort(403)
        contact = (request.form.get('contact_name') or '').strip()
        company = (request.form.get('company_name') or '').strip()
        email = (request.form.get('email') or '').strip()
        phone = (request.form.get('phone') or '').strip()
        notes = (request.form.get('notes') or '').strip()
        if not contact or not company:
            flash('Client name and company name are required.', 'error')
        else:
            now = utcnow()
            with connection(current_app) as db:
                client_id = db.insert_id(
                    '''INSERT INTO clients (contact_name, company_name, email, phone, notes, created_at, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?)''',
                    (contact, company, email, phone, notes, now, now),
                )
                audit(db, user['id'], 'client.create', company)
            return redirect(url_for('admin.client_detail', client_id=client_id))
    query = (request.args.get('q') or '').strip()
    with connection(current_app) as db:
        if query:
            like = f'%{query}%'
            rows = db.execute(
                '''SELECT * FROM clients WHERE company_name LIKE ? OR contact_name LIKE ? OR email LIKE ?
                   ORDER BY company_name''',
                (like, like, like),
            )
        else:
            rows = db.execute('SELECT * FROM clients ORDER BY company_name')
        records = [row_dict(row) for row in rows]
    return render_template('admin/clients.html', clients=records, query=query)


@bp.route('/clients/<int:client_id>', methods=['GET', 'POST'])
@login_required
def client_detail(client_id):
    user = request.admin_user
    with connection(current_app) as db:
        client = db.execute('SELECT * FROM clients WHERE id=?', (client_id,)).fetchone()
        if not client:
            abort(404)
        if request.method == 'POST':
            contact = (request.form.get('contact_name') or '').strip()
            company = (request.form.get('company_name') or '').strip()
            if not contact or not company:
                flash('Client name and company name are required.', 'error')
            else:
                db.execute(
                    '''UPDATE clients SET contact_name=?, company_name=?, email=?, phone=?, notes=?, updated_at=?
                       WHERE id=?''',
                    (contact, company, (request.form.get('email') or '').strip(),
                     (request.form.get('phone') or '').strip(), (request.form.get('notes') or '').strip(),
                     utcnow(), client_id),
                )
                audit(db, user['id'], 'client.update', str(client_id))
                flash('Client record saved.', 'ok')
                client = db.execute('SELECT * FROM clients WHERE id=?', (client_id,)).fetchone()
        history_sql = '''SELECT b.*, s.name AS stand_name FROM bookings b
                         JOIN stands s ON s.id = b.stand_pk WHERE b.client_id=?'''
        params = [client_id]
        if user['role'] == 'sales_rep':
            history_sql += ' AND b.sales_rep_id=?'
            params.append(user['id'])
        history_sql += ' ORDER BY b.created_at DESC'
        history = [row_dict(row) for row in db.execute(history_sql, params)]
        weeks = {}
        for booking in history:
            weeks[booking['id']] = [row_dict(row) for row in db.execute(
                'SELECT iso_year, iso_week FROM booking_weeks WHERE booking_id=? ORDER BY iso_year, iso_week',
                (booking['id'],),
            )]
    return render_template('admin/client_detail.html', client=row_dict(client), history=history, weeks=weeks)


@bp.get('/bookings')
@login_required
def bookings():
    user = request.admin_user
    with connection(current_app) as db:
        sql = '''SELECT b.*, c.company_name, c.contact_name, u.display_name AS rep_name, s.name AS stand_name
                 FROM bookings b
                 JOIN clients c ON c.id = b.client_id
                 JOIN stands s ON s.id = b.stand_pk
                 LEFT JOIN users u ON u.id = b.sales_rep_id'''
        params = []
        if user['role'] == 'sales_rep':
            sql += ' WHERE b.sales_rep_id=?'
            params.append(user['id'])
        sql += ' ORDER BY b.created_at DESC'
        records = [row_dict(row) for row in db.execute(sql, params)]
        weeks = {}
        for booking in records:
            weeks[booking['id']] = [row_dict(row) for row in db.execute(
                'SELECT iso_year, iso_week FROM booking_weeks WHERE booking_id=? ORDER BY iso_year, iso_week',
                (booking['id'],),
            )]
    return render_template('admin/bookings.html', bookings=records, weeks=weeks)


@bp.route('/bookings/new', methods=['GET', 'POST'])
@login_required
def booking_new():
    user = request.admin_user
    error = None
    form = {
        'client_id': request.form.get('client_id') or request.args.get('client_id', ''),
        'stand_id': request.form.get('stand_id') or request.args.get('stand_id', ''),
        'position': request.form.get('position') or request.args.get('position', ''),
        'iso_year': request.form.get('iso_year') or str(date.today().isocalendar()[0]),
        'weeks': request.form.get('weeks') or request.args.get('weeks', ''),
        'sales_rep_id': request.form.get('sales_rep_id') or '',
        'notes': request.form.get('notes') or '',
    }
    if request.method == 'POST':
        try:
            weeks = parse_week_list(form['weeks'], form['iso_year'])
            with connection(current_app) as db:
                booking_id = create_booking(
                    db,
                    client_id=int(form['client_id']),
                    stand_code=form['stand_id'],
                    position=form['position'],
                    weeks=weeks,
                    user=user,
                    sales_rep_id=int(form['sales_rep_id']) if form['sales_rep_id'] else None,
                    notes=form['notes'].strip(),
                )
            flash('Booking saved. Those positions are now unavailable for the selected weeks.', 'ok')
            return redirect(url_for('admin.booking_detail', booking_id=booking_id))
        except BookingConflict as exc:
            error = str(exc)
        except (ValueError, TypeError) as exc:
            error = str(exc) if str(exc) else 'Please check the booking details.'
    with connection(current_app) as db:
        clients = [row_dict(row) for row in db.execute('SELECT * FROM clients ORDER BY company_name')]
        stands = [row_dict(row) for row in db.execute('SELECT * FROM stands ORDER BY stand_id')]
        reps = [row_dict(row) for row in db.execute(
            "SELECT id, display_name, commission_rate FROM users WHERE role='sales_rep' AND active=1 ORDER BY display_name"
        )]
    return render_template(
        'admin/booking_form.html', clients=clients, stands=stands, reps=reps, form=form, error=error,
    )


@bp.get('/bookings/<int:booking_id>')
@login_required
def booking_detail(booking_id):
    user = request.admin_user
    with connection(current_app) as db:
        booking = db.execute(
            '''SELECT b.*, c.company_name, c.contact_name, c.email, c.phone, s.name AS stand_name,
                      s.location, u.display_name AS rep_name
               FROM bookings b
               JOIN clients c ON c.id = b.client_id
               JOIN stands s ON s.id = b.stand_pk
               LEFT JOIN users u ON u.id = b.sales_rep_id
               WHERE b.id=?''',
            (booking_id,),
        ).fetchone()
        if not booking:
            abort(404)
        if user['role'] == 'sales_rep' and booking['sales_rep_id'] != user['id']:
            abort(403)
        weeks = [row_dict(row) for row in db.execute(
            'SELECT iso_year, iso_week FROM booking_weeks WHERE booking_id=? ORDER BY iso_year, iso_week',
            (booking_id,),
        )]
    return render_template('admin/booking_detail.html', booking=row_dict(booking), weeks=weeks)


@bp.get('/requests')
@roles_required(*ADMIN_ROLES)
def requests_list():
    with connection(current_app) as db:
        rows = []
        for row in db.execute('SELECT * FROM booking_requests ORDER BY created_at DESC'):
            payload = __import__('json').loads(row['payload'])
            rows.append({**row_dict(row), 'payload': payload})
    return render_template('admin/requests.html', requests=rows)


@bp.route('/requests/<reference>', methods=['GET', 'POST'])
@roles_required(*ADMIN_ROLES)
def request_detail(reference):
    import json
    user = request.admin_user
    error = None
    if request.method == 'POST':
        try:
            with connection(current_app) as db:
                row = db.execute('SELECT * FROM booking_requests WHERE reference=?', (reference,)).fetchone()
                if not row:
                    abort(404)
                payload = json.loads(row['payload'])
                stands = {stand['venue_id']: row_dict(stand) for stand in db.execute('SELECT * FROM stands')}
                client_id = request.form.get('client_id')
                if client_id:
                    client_id = int(client_id)
                else:
                    now = utcnow()
                    client_id = db.insert_id(
                        '''INSERT INTO clients (contact_name, company_name, email, phone, notes, created_at, updated_at)
                           VALUES (?, ?, ?, ?, ?, ?, ?)''',
                        (payload.get('name') or 'Unknown', payload.get('company') or payload.get('name') or 'Unknown',
                         payload.get('email') or '', payload.get('phone') or '', payload.get('notes') or '', now, now),
                    )
                iso_year = int(request.form.get('iso_year') or date.today().isocalendar()[0])
                week_text = request.form.get('weeks') or ''
                weeks = parse_week_list(week_text, iso_year) if week_text.strip() else weeks_from_request_payload(payload)
                created = []
                for placement in payload.get('placements') or []:
                    stand = stands.get(placement.get('venue_id'))
                    position = SLOT_TO_POSITION.get(placement.get('slot_id'))
                    if not stand or not position:
                        raise ValueError('A requested placement could not be matched to a stand position.')
                    created.append(create_booking(
                        db, client_id=client_id, stand_code=stand['stand_id'], position=position,
                        weeks=weeks, user=user,
                        sales_rep_id=int(request.form['sales_rep_id']) if request.form.get('sales_rep_id') else None,
                        request_reference=reference, notes=f'Converted from {reference}',
                    ))
                if not created:
                    raise ValueError('This request has no placements to convert.')
                db.execute("UPDATE booking_requests SET status=? WHERE reference=?", ('converted', reference))
                audit(db, user['id'], 'request.convert', reference)
            flash('Request converted into confirmed booking(s).', 'ok')
            return redirect(url_for('admin.booking_detail', booking_id=created[0]))
        except BookingConflict as exc:
            error = str(exc)
        except (ValueError, TypeError) as exc:
            error = str(exc) if str(exc) else 'This request could not be converted.'
    with connection(current_app) as db:
        row = db.execute('SELECT * FROM booking_requests WHERE reference=?', (reference,)).fetchone()
        if not row:
            abort(404)
        payload = json.loads(row['payload'])
        clients = [row_dict(item) for item in db.execute('SELECT * FROM clients ORDER BY company_name')]
        stands = {stand['venue_id']: row_dict(stand) for stand in db.execute('SELECT * FROM stands')}
        reps = [row_dict(item) for item in db.execute(
            "SELECT id, display_name FROM users WHERE role='sales_rep' AND active=1 ORDER BY display_name"
        )]
        mapped = []
        for placement in payload.get('placements') or []:
            stand = stands.get(placement.get('venue_id'))
            mapped.append({
                **placement,
                'stand_id': stand['stand_id'] if stand else '',
                'admin_position': SLOT_TO_POSITION.get(placement.get('slot_id'), placement.get('position')),
            })
        default_weeks = weeks_from_request_payload(payload)
        default_week_labels = ', '.join(f'{year}-W{week:02d}' for year, week in default_weeks)
    return render_template(
        'admin/request_detail.html', request_row=row_dict(row), payload=payload, mapped=mapped,
        clients=clients, reps=reps, error=error, default_weeks=default_weeks,
        default_week_labels=default_week_labels,
    )


@bp.get('/commissions')
@login_required
def commissions():
    user = request.admin_user
    with connection(current_app) as db:
        sql = '''SELECT b.*, c.company_name, u.display_name AS rep_name
                 FROM bookings b JOIN clients c ON c.id = b.client_id
                 LEFT JOIN users u ON u.id = b.sales_rep_id
                 WHERE b.sales_rep_id IS NOT NULL'''
        params = []
        if user['role'] == 'sales_rep':
            sql += ' AND b.sales_rep_id=?'
            params.append(user['id'])
        sql += ' ORDER BY b.created_at DESC'
        records = [row_dict(row) for row in db.execute(sql, params)]
        total = sum(item['commission_pence'] or 0 for item in records)
        reps = []
        if user['role'] in ADMIN_ROLES:
            reps = [row_dict(row) for row in db.execute(
                '''SELECT u.id, u.display_name, u.email, u.commission_rate,
                          COALESCE(SUM(b.commission_pence), 0) AS commission_pence,
                          COUNT(b.id) AS bookings
                   FROM users u LEFT JOIN bookings b ON b.sales_rep_id = u.id
                   WHERE u.role='sales_rep' GROUP BY u.id, u.display_name, u.email, u.commission_rate
                   ORDER BY u.display_name'''
            )]
    return render_template('admin/commissions.html', bookings=records, total=total, reps=reps)


@bp.route('/users', methods=['GET', 'POST'])
@roles_required('super_admin')
def users():
    if request.method == 'POST':
        email = (request.form.get('email') or '').strip().lower()
        name = (request.form.get('display_name') or '').strip()
        role = request.form.get('role') or ''
        rate = request.form.get('commission_rate') or str(DEFAULT_COMMISSION)
        password = request.form.get('password') or secrets.token_urlsafe(10)
        try:
            if not EMAIL_RE.fullmatch(email) or not name or role not in ROLES:
                raise ValueError('Enter a name, valid email and role.')
            rate_value = float(rate)
            if not 0 <= rate_value <= 1:
                raise ValueError('Commission rate must be between 0 and 1, for example 0.10.')
            with connection(current_app) as db:
                db.execute(
                    '''INSERT INTO users (email, password_hash, display_name, role, commission_rate, active, created_at)
                       VALUES (?, ?, ?, ?, ?, 1, ?)''',
                    (email, generate_password_hash(password), name, role, rate_value, utcnow()),
                )
                audit(db, request.admin_user['id'], 'user.create', email)
            flash(f'User created. One-time password: {password}', 'ok')
        except integrity_errors():
            flash('That email is already registered.', 'error')
        except ValueError as exc:
            flash(str(exc), 'error')
        return redirect(url_for('admin.users'))
    with connection(current_app) as db:
        records = [row_dict(row) for row in db.execute(
            'SELECT id, email, display_name, role, commission_rate, active, created_at FROM users ORDER BY role, display_name'
        )]
    return render_template('admin/users.html', users=records)


@bp.post('/users/<int:user_id>/rate')
@roles_required('super_admin')
def user_rate(user_id):
    try:
        rate = float(request.form.get('commission_rate'))
        if not 0 <= rate <= 1:
            raise ValueError
    except (TypeError, ValueError):
        flash('Commission rate must be between 0 and 1.', 'error')
        return redirect(url_for('admin.users'))
    with connection(current_app) as db:
        db.execute('UPDATE users SET commission_rate=? WHERE id=?', (rate, user_id))
        audit(db, request.admin_user['id'], 'user.rate', str(user_id))
    flash('Commission rate updated.', 'ok')
    return redirect(url_for('admin.users'))


def configure_secret(app):
    secret = os.environ.get('SECRET_KEY') or os.environ.get('GKM_SECRET_KEY') or app.config.get('SECRET_KEY')
    production = bool(os.environ.get('VERCEL') or os.environ.get('FLASK_ENV') == 'production' or os.environ.get('GKM_ENV') == 'production')
    if not secret:
        if production and not app.config.get('TESTING'):
            raise RuntimeError('SECRET_KEY or GKM_SECRET_KEY must be set in production.')
        secret = 'dev-only-insecure-admin-key'
    app.secret_key = secret
    app.config.update(
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE='Lax',
        SESSION_COOKIE_SECURE=production,
    )


def register_admin(app):
    configure_secret(app)
    app.register_blueprint(bp)

    @app.cli.command('create-user')
    @click.option('--email', required=True)
    @click.option('--role', required=True, type=click.Choice(ROLES))
    @click.option('--name', default='', help='Display name')
    @click.option('--password', default=None, help='Optional password. If omitted, you are prompted.')
    @click.option('--generate-password', is_flag=True, help='Generate a one-time password instead of prompting.')
    @click.option('--commission-rate', default=DEFAULT_COMMISSION, type=float, show_default=True)
    def create_user(email, role, name, password, generate_password, commission_rate):
        """Create an admin-portal user. Passwords are never stored in source."""
        email = email.strip().lower()
        if not EMAIL_RE.fullmatch(email):
            raise click.ClickException('Enter a valid email address.')
        if not 0 <= commission_rate <= 1:
            raise click.ClickException('Commission rate must be between 0 and 1.')
        generated = None
        if generate_password or (password is None and not click.get_text_stream('stdin').isatty()):
            generated = secrets.token_urlsafe(12)
            password = generated
        elif password is None:
            password = click.prompt('Password', hide_input=True, confirmation_prompt=True)
        display = name.strip() or email.split('@')[0]
        with connection(app) as db:
            try:
                db.execute(
                    '''INSERT INTO users (email, password_hash, display_name, role, commission_rate, active, created_at)
                       VALUES (?, ?, ?, ?, ?, 1, ?)''',
                    (email, generate_password_hash(password), display, role, commission_rate, utcnow()),
                )
            except integrity_errors() as error:
                raise click.ClickException('That email is already registered.') from error
        click.echo(f'Created {ROLE_LABELS[role]} {email}.')
        if generated:
            click.echo(f'One-time password: {generated}')

    @app.cli.command('seed-dev-users')
    @click.option('--force', is_flag=True, help='Allow running when GKM_DEV_SEED is unset, for local tests.')
    def seed_dev_users(force):
        """Create placeholder local users. Requires GKM_DEV_SEED=1. Never use in production."""
        if os.environ.get('VERCEL') or os.environ.get('GKM_ENV') == 'production':
            raise click.ClickException('Development seed is disabled in production.')
        if os.environ.get('GKM_DEV_SEED') != '1' and not force:
            raise click.ClickException('Set GKM_DEV_SEED=1 to seed placeholder local users.')
        people = [
            ('superadmin@example.invalid', 'Super Admin', 'super_admin'),
            ('simon@example.invalid', 'Simon', 'admin'),
            ('chris@example.invalid', 'Chris', 'admin'),
            ('sally@example.invalid', 'Sally', 'admin'),
            ('steve@example.invalid', 'Steve', 'admin'),
            ('katie@example.invalid', 'Katie', 'sales_rep'),
            ('matt@example.invalid', 'Matt', 'sales_rep'),
        ]
        created = []
        with connection(app) as db:
            for email, name, role in people:
                existing = db.execute('SELECT id FROM users WHERE email=?', (email,)).fetchone()
                if existing:
                    continue
                password = secrets.token_urlsafe(10)
                db.execute(
                    '''INSERT INTO users (email, password_hash, display_name, role, commission_rate, active, created_at)
                       VALUES (?, ?, ?, ?, ?, 1, ?)''',
                    (email, generate_password_hash(password), name, role, DEFAULT_COMMISSION, utcnow()),
                )
                created.append((email, role, password))
        if not created:
            click.echo('Placeholder users already exist.')
            return
        click.echo('Created local placeholder users. Store these one-time passwords securely:')
        for email, role, password in created:
            click.echo(f'  {email} ({role}): {password}')

    @app.cli.command('seed-team')
    @click.option('--super-admin-email', envvar='GKM_SUPER_ADMIN_EMAIL', default='')
    @click.option('--simon-email', envvar='GKM_SIMON_EMAIL', default='')
    @click.option('--chris-email', envvar='GKM_CHRIS_EMAIL', default='')
    @click.option('--sally-email', envvar='GKM_SALLY_EMAIL', default='')
    @click.option('--steve-email', envvar='GKM_STEVE_EMAIL', default='')
    @click.option('--katie-email', envvar='GKM_KATIE_EMAIL', default='')
    @click.option('--matt-email', envvar='GKM_MATT_EMAIL', default='')
    def seed_team(super_admin_email, simon_email, chris_email, sally_email, steve_email, katie_email, matt_email):
        """Create named team accounts from emails supplied by option or environment. Passwords are generated."""
        people = [
            (super_admin_email, 'Super Admin', 'super_admin'),
            (simon_email, 'Simon', 'admin'),
            (chris_email, 'Chris', 'admin'),
            (sally_email, 'Sally', 'admin'),
            (steve_email, 'Steve', 'admin'),
            (katie_email, 'Katie', 'sales_rep'),
            (matt_email, 'Matt', 'sales_rep'),
        ]
        created = []
        with connection(app) as db:
            for email, name, role in people:
                email = (email or '').strip().lower()
                if not email:
                    continue
                if not EMAIL_RE.fullmatch(email):
                    raise click.ClickException(f'Invalid email for {name}.')
                if db.execute('SELECT id FROM users WHERE email=?', (email,)).fetchone():
                    click.echo(f'Skipped existing {email}.')
                    continue
                password = secrets.token_urlsafe(12)
                db.execute(
                    '''INSERT INTO users (email, password_hash, display_name, role, commission_rate, active, created_at)
                       VALUES (?, ?, ?, ?, ?, 1, ?)''',
                    (email, generate_password_hash(password), name, role, DEFAULT_COMMISSION, utcnow()),
                )
                created.append((email, role, password))
        if not created:
            click.echo('No new team users were created. Supply emails with options or GKM_*_EMAIL variables.')
            return
        click.echo('Created team users. Share these one-time passwords out of band:')
        for email, role, password in created:
            click.echo(f'  {email} ({role}): {password}')

    return bp
