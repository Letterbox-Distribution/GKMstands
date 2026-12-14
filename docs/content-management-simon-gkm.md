# Content management for Simon and GKM

**Audience:** Simon and GKM (content owners)  
**Goal:** Change website content without needing deep technical knowledge — safely, and separately from server/admin access.

---

## Current situation (honest summary)

There is **no content-management system** (no WordPress, Contentful, Sanity, or in-app editor).

Today, almost all public copy and imagery live in code:

| Content | Where it lives today | Editable without code? |
|---------|----------------------|------------------------|
| Homepage headlines & body | `templates/home.html`, `templates/showcase.html` | No |
| Showcase chapter copy | `templates/showcase.html` | No |
| About / service / CTA | `templates/home.html` | No |
| Editorial photographs | `static/editorial/*.webp` | No (replace files + paths) |
| Hero / stand opening images | `static/environments/*` | No |
| Client / magazine logos | `static/magazine-logos/`, `static/client-logos.mjs` | No |
| Venue names, rates, cities | `data/venues.json` | File edit only (still needs deploy) |
| Booking form labels | `templates/booking.html` | No |
| Contact email (fallback) | `templates/booking.html` (`info@gkml.co.uk`) | No |
| Brand mark | `static/goldkey-select.png` + SVG in `edition-brand.html` | No |
| Campaign requests from visitors | Private SQLite (`instance/`) | Review via CLI (ops) |

**Simon and GKM cannot currently manage the public website without editing source files or asking a developer.**

Booking requests are **not** the same as editing the website: visitors submit requests; the team reviews the queue. That does not change homepage marketing content.

---

## What you can do today (without a CMS)

### A. Request a content change (recommended short-term)

1. Write the exact new wording (or attach the approved image).
2. Note which section: Showcase / Clients / About / Service / Plan page / Footer.
3. Send to the technical owner.
4. They edit templates/assets, run QA, and deploy **only after approval**.

### B. Review campaign requests (ops)

If the Flask app is running with access to the booking database:

```bash
python -m flask --app app booking-requests
python -m flask --app app booking-requests --reference GKE-…
```

This is **request handling**, not marketing CMS. Keep the database and customer artwork private (`instance/` is git-ignored).

### C. Venue / rate updates (technical-assisted)

Demo inventory is in `data/venues.json`. Real production inventory should replace this with evidence-backed data. Treat this as a controlled data update + deploy, not casual editing.

---

## Permissions model (required)

Separate **content** from **technical administration**:

| Role | People | May do | Must not do |
|------|--------|--------|-------------|
| Content editors | Simon, GKM marketing | Edit approved marketing copy, swap approved images, contact blurb | Deploy, change secrets, install packages, edit booking DB schema |
| Technical admins | Developers / hosting owners | Deploy, env keys, domains, DB backups, security | Overwrite approved marketing copy without GKM sign-off |

Until a CMS exists, content editors send change requests; technical admins apply them.

---

## Proposed simplest maintainable solution (before a full CMS)

Do **not** introduce WordPress or a headless CMS yet unless GKM needs multi-author workflows, scheduling, or media libraries.

### Option 1 — Content JSON (simplest durable approach)

1. Extract editable strings and image paths into e.g. `data/site-content.json`:
   - Homepage titles, paragraphs, CTAs, alt text
   - Contact email / phone / company name
   - About / service copy
2. Templates read that file via Flask context.
3. Simon/GKM edit JSON (or a tiny password-protected `/admin/content` form that writes the same JSON).
4. Developers retain Git review for production publishes, or a “draft → publish” flag.

**Pros:** Small, fits this Flask app, no new SaaS.  
**Cons:** Still needs a deploy or a writeable server path; JSON is not as friendly as a rich editor.

### Option 2 — Guided Git edits (zero new infrastructure)

1. Content owners use GitHub’s web UI to edit only `data/site-content.json` (after Option 1 extract) or clearly marked HTML sections.
2. Open a pull request; developer reviews and merges.
3. Deploy from `main` after approval.

**Pros:** Audit trail, free, matches current repo.  
**Cons:** Requires basic GitHub comfort; easy to break HTML if editing templates directly.

### Option 3 — Full CMS (later)

Only if Options 1–2 fail (many editors, frequent image swaps, non-technical workflow). Prefer a headless CMS with roles; keep this site as the front end. Higher cost and ops overhead.

**Recommendation:** Implement **Option 1** (content JSON + optional simple admin), keep deploy/secrets with technical admins, train Simon/GKM on the JSON fields or a one-page editor. Defer a commercial CMS.

---

## Content areas that should be covered by that mechanism

When building the content layer, include at least:

- [ ] Homepage showcase headlines and supporting lines (all chapters)
- [ ] Clients intro line
- [ ] About section
- [ ] Service section + feature bullets
- [ ] Closing CTA
- [ ] Hero / editorial image paths and alt text
- [ ] Contact email, phone, company legal name (footer / booking)
- [ ] Booking page intro copy (not visitor-submitted data)
- [ ] Meta title and description (SEO)

Exclude from content editors (technical only):

- Pricing logic, matching rules, WebGL/stand geometry
- API keys, `GKM_SECRET_KEY`, hosting config
- Booking database and customer artwork files

---

## Interim cheat sheet — “where is the copy?”

| If you want to change… | Ask the developer to open… |
|------------------------|----------------------------|
| “A place for your brand” / showcase chapters | `templates/showcase.html` |
| Clients / About / Service / closing | `templates/home.html` |
| Plan your campaign page | `templates/booking.html` |
| Header / footer links | `templates/edition-base.html` |
| Stand opening picture | `static/environments/` + paths in `home.html` / `showcase.html` (see `homepage-image-replacement.md`) |
| Magazine logos | `static/client-logos.mjs` + `static/magazine-logos/` |
| Venue list / rates | `data/venues.json` |

---

## After the approved stand image arrives

Follow `docs/homepage-image-replacement.md`. Content owners supply the master file and alt text; technical owners optimise WebP, wire templates, and run the QA checklist before deploy.
