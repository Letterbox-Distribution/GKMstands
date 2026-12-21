import hashlib
import gzip
from functools import lru_cache
import re
import json
import os
from pathlib import Path
from flask import Flask, render_template, jsonify, request, make_response
from bookings import register_booking_routes, booking_inventory
from admin import register_admin, iso_weeks_from
from database import booked_weeks_for_public, connection as db_connection
from datetime import date
ROOT = Path(__file__).parent
app = Flask(__name__)
app.config.update(TEMPLATES_AUTO_RELOAD=True, SEND_FILE_MAX_AGE_DEFAULT=0)
@lru_cache(maxsize=64)
def compressed_static(path, modified, size):
    return gzip.compress(Path(path).read_bytes(), compresslevel=6)

@lru_cache(maxsize=64)
def asset_digest(filename, modified, size):
    return hashlib.sha256((ROOT / 'static' / filename).read_bytes()).hexdigest()[:12]

def versioned_asset(filename):
    stat = (ROOT / 'static' / filename).stat()
    return '/static/' + filename + '?v=' + asset_digest(filename, stat.st_mtime_ns, stat.st_size)

STYLE_FILES = (
    'vendor/fonts.css', 'style.css', 'premium.css', 'map-workspace.css',
    'friendly.css', 'one-page.css', 'sections.css', 'location-explorer.css',
    'luxury.css', 'guided-placement.css', 'client-logos.css', 'clear-flow.css',
    'venue-photos.css', 'planner-polish.css', 'entry-screen.css', 'showcase.css', 'edition-pages.css',
)
STYLE_BUNDLES = {}

@lru_cache(maxsize=8)
def style_bundle(revision):
    content = '\n'.join((ROOT / 'static' / name).read_text(encoding='utf-8-sig') for name in STYLE_FILES)
    content = re.sub(r'url\((/static/vendor/[^)]+\.woff2)\)', lambda match: 'url(' + versioned_asset(match.group(1)[8:]) + ')', content)
    digest = hashlib.sha256(content.encode()).hexdigest()[:12]
    STYLE_BUNDLES[digest] = content
    return '/assets/site-' + digest + '.css'

def current_style_bundle():
    revision = tuple((ROOT / 'static' / name).stat().st_mtime_ns for name in STYLE_FILES) + tuple(path.stat().st_mtime_ns for path in sorted((ROOT / 'static/vendor').glob('*.woff2')))
    return style_bundle(revision)

@app.get('/assets/site-<digest>.css')
def showcase_styles(digest):
    current_style_bundle()
    if digest not in STYLE_BUNDLES:
        return '', 404
    response = make_response(STYLE_BUNDLES[digest])
    response.mimetype = 'text/css'
    response.set_etag(digest, weak=True)
    response.make_conditional(request)
    response.headers['Cache-Control'] = 'public, max-age=31536000, immutable'
    response.vary.add('Accept-Encoding')
    if response.status_code == 200 and 'gzip' in request.accept_encodings:
        response.set_data(gzip.compress(response.get_data(), compresslevel=6))
        response.headers['Content-Encoding'] = 'gzip'
    return response

@app.after_request
def cache_static(response):
    if request.path.startswith('/api/booking-requests') or request.path.startswith('/api/availability') or request.path.startswith('/admin'):
        response.headers['Cache-Control'] = 'no-store'
    if request.endpoint != 'static':
        return response
    filename = request.view_args.get('filename', '')
    # Only content-versioned media get a long lifetime. Editable code revalidates.
    versioned = bool(request.args.get('v')) or bool(re.search(r'-[0-9a-f]{12}\.', filename))
    response.headers['Cache-Control'] = 'public, max-age=31536000, immutable' if versioned else 'no-cache'
    if response.status_code == 200 and filename.endswith(('.mjs', '.js', '.css', '.woff2')):
        response.vary.add('Accept-Encoding')
        if 'gzip' in request.accept_encodings:
            path = ROOT / 'static' / filename
            stat = path.stat()
            if stat.st_size > 1024:
                original_body = response.response
                response.direct_passthrough = False
                response.set_data(compressed_static(str(path), stat.st_mtime_ns, stat.st_size))
                if hasattr(original_body, 'close'):
                    original_body.close()
                response.headers['Content-Encoding'] = 'gzip'
                etag, _ = response.get_etag()
                if etag:
                    response.set_etag(etag, weak=True)
    return response

def map_key():
    config = ROOT / 'config.local.json'
    local = json.loads(config.read_text()) if config.exists() else {}
    return os.environ.get('OS_MAPS_API_KEY', local.get('OS_MAPS_API_KEY', ''))
def load_venues():
    return json.loads((ROOT / 'data/venues.json').read_text(encoding='utf-8'))

booking_form_token = register_booking_routes(app, lambda: booking_inventory(load_venues()))
register_admin(app)

def edition_context():
    return {'showcase_styles': current_style_bundle(), 'font_url': versioned_asset('vendor/manrope-0.woff2')}

@app.get('/')
def index():
    showcase = request.args.get('view', os.environ.get('GKM_HOME_VIEW', 'showcase')) != 'original'
    if showcase:
        return render_template('home.html', home=True, campaign_url='/plan', **edition_context())
    return render_template('index.html', venues=load_venues(), os_key=map_key(), showcase=False, **edition_context())

@app.get('/plan')
@app.get('/booking')
def plan_campaign():
    response = make_response(render_template('booking.html', home=False, venues=booking_inventory(load_venues()), os_key=map_key(), booking_token=booking_form_token(), **edition_context()))
    response.headers['Cache-Control'] = 'no-store'
    return response

@app.get('/api/venues')
def inventory():
    return jsonify(json.loads((ROOT / 'data/venues.json').read_text(encoding='utf-8')))

@app.get('/api/availability')
def public_availability():
    start = request.args.get('start', '')
    try:
        weeks = int(request.args.get('weeks', '1'))
        if not start or not 1 <= weeks <= 52:
            return jsonify(booked=[])
        begin = date.fromisoformat(start)
        iso = begin.isocalendar()
        iso_year, iso_week = iso.year, iso.week
        requested = iso_weeks_from(iso_year, iso_week, weeks)
        with db_connection(app) as db:
            booked = booked_weeks_for_public(db, requested)
        response = jsonify(booked=booked)
        response.headers['Cache-Control'] = 'no-store'
        return response
    except ValueError:
        return jsonify(booked=[]), 400
if __name__ == '__main__':
    app.run(host='127.0.0.1', port=5000, debug=False)
