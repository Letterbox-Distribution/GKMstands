# GKM Stands / GoldKey Edition — Website audit & handoff

**Date:** 8 December 2026  
**Scope:** Phase 1–4 audit, homepage image replacement status, CMS review, QA, deployment  
**Constraint:** No production deploy without explicit approval. Design language and approved marketing copy preserved.

---

## Phase 1 — Existing website audit

### Frontend architecture

| Item | Detail |
|------|--------|
| Stack | Flask 3.x + Jinja2 templates + vanilla ES modules (no SPA framework, no Node build for the site itself) |
| Entry | `app.py` serves `/` (editorial showcase home) and `/plan` / `/booking` (campaign request) |
| Home template | `templates/home.html` → includes `templates/showcase.html` → extends `templates/edition-base.html` |
| Styles | Bundled at runtime into a fingerprinted `/assets/site-<digest>.css` from ordered CSS in `STYLE_FILES` |
| Stand visualisation | WebGL OffscreenCanvas worker (`showcase-render.worker.mjs`) with main-thread fallback |
| Data | Demo venues in `data/venues.json`; booking requests in private SQLite under `instance/` |
| Tests | Node (`npm test`, browser/Playwright suites) + Python unittest for bookings/cache |

Key folders: `templates/`, `static/`, `data/`, `docs/`, `scripts/`, `tests/`.

### Homepage components

Current public homepage (`/`):

1. **Entry screen** — GoldKey \| Edition brand gate (`entry-screen.html`)
2. **Showcase hero** — sticky scroll chapters + instant opening images + live 3D stand
3. **Clients** — magazine logo grid (lazy-loaded)
4. **About** — story copy + hotel editorial image
5. **The service** — A5 story + CTA to `/plan`
6. **Closing CTA** — “Your next chapter starts here.”

Legacy planner-on-home remains at `/?view=original` (`templates/index.html`).

### Current homepage hero images

| Role | Path | Size | Notes |
|------|------|------|-------|
| **Primary opening (desktop)** | `static/environments/instant-panorama-desktop.webp` | 5760×1485, ~136 KB | Preloaded `fetchpriority="high"`; media ≥761px |
| **Primary opening (mobile)** | `static/environments/instant-panorama-mobile.webp` | 2700×1134, ~42 KB | Preloaded; media ≤760px |
| Fallback poster | Same panorama pair in `.showcase-poster` | — | Used if WebGL fails |
| Live stand | Canvas via worker | — | Replaces instant image after first frame |
| Legacy photo hero | `static/environments/goldkey-airport-hero-luxury.webp` | 1902×827, ~465 KB | Only on `/?view=original` |

Referenced in:

- `templates/home.html` (preload links)
- `templates/showcase.html` (`picture.showcase-instant` / fallback)
- Framing script in `showcase.html` (`--opening-scale`, `--opening-top`)
- CSS: `static/showcase.css` (`.showcase-instant`)

### Image assets (homepage-related)

Also used below the fold / in 3D:

- Editorial story: `static/editorial/hotel-editorial-{600,1100}.webp`, `a5-editorial-{600,1100}.webp`
- Room textures for 3D: `hotel-wall-showcase.webp`, airport lounge PNGs (larger; lazy / worker-loaded)
- Logo: `static/goldkey-select.png` (prototype wordmark adaptation)
- Screen advert: `static/video/goldkey-advert-cinematic.mp4` + WebP posters

### Responsive layouts

Primary breakpoints in use:

- **760px** — mobile showcase / edition story / header
- **1000–1050px** — tablet story and booking layout
- **1700px** — wide booking sidebar

Showcase: sticky full-viewport stage; desktop media right ~61%, copy left; mobile stacks media under copy. Instant opening image is framed (not stretched) via JS scale to keep the stand visible.

### Content management (summary)

**No CMS.** Simon and GKM cannot change homepage text, images, contact/business copy, or marketing content without editing source files (or a developer doing so). See `docs/content-management-simon-gkm.md`.

Existing non-code “management” today:

- **Venue/rate fixtures:** edit `data/venues.json` (still requires deploy)
- **Booking request queue:** CLI `python -m flask --app app booking-requests` (ops, not public CMS)
- **Visitor artwork:** browser-local only on showcase; optional upload with booking request (stored privately)

### Navigation

Header (`edition-base.html`): GoldKey Edition home · The stand · About · Plan your campaign  
Footer: Gold Key Media · The service · Plan your campaign  
Skip link to `#main-content`. Official corporate site linked from About copy (`gkml.co.uk/about-us`).

### SEO configuration

Present:

- `lang="en-GB"`
- Unique `<title>` / `<meta name="description">` on edition base and booking page
- Semantic headings, alt text on key images, skip link

Missing / weak:

- No Open Graph / Twitter Card tags
- No `canonical` URL
- No `robots.txt` or `sitemap.xml`
- Favicon is empty data URI (`data:,`)
- Root static `index.html` export may diverge from live Flask `home.html` route (see deployment)

### Deployment process

| Piece | Status |
|-------|--------|
| Remote | `https://github.com/Letterbox-Distribution/GKMstands.git` (`main`) |
| `vercel.json` | Schema stub only — no rewrites/routes configured |
| `scripts/export-vercel.py` | Writes root `index.html` + `static/site.css` from **`templates/index.html` with `showcase=True`**, not from current `home.html` editorial page |
| `.vercelignore` | Excludes docs, tests, venv, instance |
| Local run | `python3 app.py` → http://127.0.0.1:5000 |
| Production | **Do not deploy without explicit approval** |

Flask features needed in production for full site: booking API + SQLite (`instance/`), optional `OS_MAPS_API_KEY`, `GKM_SECRET_KEY`, style bundle endpoint. A pure static Vercel export will not support campaign request persistence unless rebuilt.

---

## Phase 2 — Homepage image replacement

### Status: **PENDING — approved asset not in repository**

No new approved GKM advertising-stand photograph was found in the repo (searched environments, docs, designs, and common naming patterns). Existing heroes are generated/illustrative showcase openings or the legacy airport lounge composite — **not** a newly approved product photo to swap in blindly.

**Do not** replace with unrelated stock imagery.

### Required asset (when Simon/GKM supply it)

Place the master under a clear pending path, then optimise:

```
static/environments/approved/
  gkm-stand-hero-source.jpg   # or .png — full-resolution master (keep)
  gkm-stand-hero-desktop.webp # target ~2400–3200px wide, quality-tuned
  gkm-stand-hero-mobile.webp  # target ~1200–1600px wide, stand-centred crop
```

**Technical requirements:**

| Requirement | Guidance |
|-------------|----------|
| Quality | Sharp stand detail; magazines/A5 pockets readable if visible |
| Aspect | Desktop wide panoramic or 16:9–ish matching current stage; mobile taller crop with stand centred |
| Crop | Keep full stand (base → screen) clear of edges; avoid cutting shelves |
| Formats | WebP primary; optional AVIF; keep master JPG/PNG for regenerations |
| File size | Desktop ideally ≤250 KB; mobile ≤100 KB after compression |
| Alt text | e.g. `GoldKey Edition advertising stand with magazine and A5 leaflet holders` (confirm with GKM) |
| CLS | Keep explicit width/height or reserved stage; preload via existing `home.html` links |
| Wiring | Update `templates/home.html` preloads + `templates/showcase.html` `<picture>` sources; regenerate opening framing if composition changes; re-run `npm run test:hero` |

Detail checklist: `docs/homepage-image-replacement.md`.

---

## Phase 3 — Content management

**Verdict:** Simon and GKM **cannot** currently manage homepage text, images, contact/business info, or marketing content without source edits.

**Recommended simplest path (before introducing a full CMS):** content JSON + thin admin or guided Git edits. Full proposal and role separation: `docs/content-management-simon-gkm.md`.

---

## Phase 4 — Quality assurance

Runnable suites (local app required for browser tests):

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python app.py   # terminal 1
npm install               # once
npm test
npm run test:browser
npm run test:hero         # BASE_URL=http://127.0.0.1:5000
npm run test:flow
npm run test:entry
npm run test:video
npm run test:booking
npm run test:cache
```

Manual / matrix checklist: `docs/qa-checklist.md`.

---

## Outstanding issues

1. **Homepage stand image replacement — PENDING** (await approved asset).
2. **No non-developer CMS** for Simon/GKM.
3. **SEO gaps:** OG/Twitter, canonical, robots, sitemap, real favicon.
4. **Static Vercel export out of date** vs Flask `home.html` editorial homepage; booking persistence needs a Python host or serverless adaptation.
5. **Demo inventory** still illustrative (`data/venues.json`); rates/venues not production-confirmed.
6. **OS Maps API key** not verified for production tiles.
7. **Logo** is a prototype PNG adaptation — approved vector master still outstanding (noted historically in verification docs).
8. **Physical device / Safari** performance not fully signed off in prior QA notes.
9. **Booking notifications** — no automatic email to the team; queue is CLI/SQLite only.
10. **Contact details** on site are minimal (`info@gkml.co.uk` in noscript booking fallback only).

---

## Deployment instructions (when approved)

**Do not run these against production until GKM explicitly approves.**

### Local verification before any deploy

1. Install deps and run Flask on loopback.
2. Smoke-check `/`, `/plan`, showcase scroll, booking submit against a temp DB.
3. Run QA checklist and automated tests above.
4. Confirm env: `GKM_SECRET_KEY`, `GKM_BOOKING_DB` (or default `instance/`), optional `OS_MAPS_API_KEY`.

### GitHub

```bash
git status
# After approval of commits only:
git push origin <branch>
```

### Vercel / static (homepage-only caution)

1. Update `scripts/export-vercel.py` to render **`home.html`** (and decide how `/plan` is hosted).
2. Regenerate: `python scripts/export-vercel.py`
3. Review `vercel.json` routes for SPA/static + API needs.
4. Deploy only after written approval.

### Flask host (full features)

Prefer a Python host (or container) that runs `app.py` / WSGI with persistent `instance/` volume for booking SQLite. Restrict booking DB and artwork outside `static/`.

---

## Deliverables index

| Deliverable | Location | Status |
|-------------|----------|--------|
| Updated homepage | `templates/home.html` + showcase | Unchanged; image swap **pending** |
| Optimised hero assets | `static/environments/…` | Spec ready; asset **pending** |
| Responsive verification | `docs/qa-checklist.md` | Checklist ready |
| CMS instructions | `docs/content-management-simon-gkm.md` | Ready |
| QA checklist | `docs/qa-checklist.md` | Ready |
| Outstanding + deploy | This document | Ready |
