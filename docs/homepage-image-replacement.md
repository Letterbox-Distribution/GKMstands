# Homepage image replacement

**Status: PENDING** — approved GKM stand image not present in the repository.

No unrelated stock image will be used. Existing opening assets remain live until the approved photograph is supplied and verified.

---

## What is live today

The public homepage (`/`) does **not** use a simple full-bleed photo hero as its only stand view. It uses:

1. A high-priority **instant opening** WebP (desktop + mobile) so the first paint shows the stand immediately.
2. A **live WebGL** stand that takes over after the first rendered frame.
3. A photographic **fallback** if WebGL is unavailable.

### Files to change when the approved image arrives

| Step | File | Change |
|------|------|--------|
| 1 | `static/environments/approved/` (new) | Store master + optimised WebPs |
| 2 | `templates/home.html` | Update `<link rel="preload" as="image" …>` hrefs |
| 3 | `templates/showcase.html` | Update `.showcase-instant` and `.showcase-poster` `<source>` / `<img>` |
| 4 | `static/showcase.css` | Only if crop/framing needs `object-position` or scale tweaks |
| 5 | Inline fit script in `showcase.html` | Retune `--opening-scale` / `--opening-top` if composition differs |
| 6 | Optional | `scripts/build-asset-versions.cjs` if versioned URLs cover these assets |
| 7 | Legacy only | `templates/index.html` luxury hero uses `goldkey-airport-hero-luxury.webp` — update only if GKM also retires that view |

### Current references

```html
<!-- templates/home.html -->
<link rel="preload" as="image" href="/static/environments/instant-panorama-mobile.webp" media="(max-width:760px)" fetchpriority="high">
<link rel="preload" as="image" href="/static/environments/instant-panorama-desktop.webp" media="(min-width:761px)" fetchpriority="high">
```

```html
<!-- templates/showcase.html (abbreviated) -->
<source media="(max-width:760px)" srcset="/static/environments/instant-panorama-mobile.webp">
<img src="/static/environments/instant-panorama-desktop.webp" fetchpriority="high" … alt="…">
```

---

## Required asset specification

Please supply one approved photograph of the **GKM advertising stand**.

### Preferred master

- Format: JPG or PNG (lossless PNG if fine detail / transparency needed)
- Resolution: at least **3000 px** on the long edge (4000+ preferred)
- Colour: sRGB
- Subject: full stand clearly visible (base, shelves, screen if present, A5/A4 holders)
- Background: clean venue or neutral setting consistent with Edition branding
- No watermarks, UI chrome, or mock website frames
- Filename suggestion: `gkm-stand-hero-source.jpg`

### Derived web assets (developer will generate)

| Asset | Suggested name | Target |
|-------|----------------|--------|
| Desktop WebP | `gkm-stand-hero-desktop.webp` | ~2400–3200 px wide, ≤ ~250 KB |
| Mobile WebP | `gkm-stand-hero-mobile.webp` | ~1200–1600 px wide, stand-centred crop, ≤ ~100 KB |
| Optional AVIF | matching names `.avif` | Same dimensions; serve via `<picture>` if adopted |

### Cropping rules

- **Desktop:** Prefer a wide frame matching the right-hand media stage; stand should sit in the visual centre-right (current CSS anchors around ~71% horizontal).
- **Mobile:** Taller crop; stand centred; keep shelves and base inside the safe area above the chapter controls (~78–90 px bottom chrome).
- Never crop through the stand’s vertical silhouette.
- Reserve width/height (or keep sticky stage) to avoid layout shift.
- Preload the correct variant with `fetchpriority="high"` as today.

### Accessibility

Confirm alt text with GKM, for example:

> GoldKey Edition advertising stand with clear magazine holders and central A5 leaflet spaces

Use the same meaning on fallback images; decorative duplicates can share or omit redundant alts carefully.

---

## Acceptance checks (after swap)

- [ ] Stand fully visible at 1440×900, 1024×768, 768×1024, 390×844
- [ ] No horizontal overflow; no large CLS on first paint
- [ ] WebP serves correctly; master not required for page load
- [ ] Instant image → WebGL handoff still smooth (or fallback poster correct)
- [ ] `npm run test:hero` and visual screenshot review pass
- [ ] Marketing copy unchanged unless GKM requests otherwise

---

## Drop-off instructions for Simon / GKM

1. Send the approved master to the technical owner (or place it in a shared drive).
2. Confirm whether it replaces **only** the showcase opening, or also the legacy `/?view=original` photo.
3. Confirm alt text and any crop preferences (e.g. “show more of the base”).
4. Do **not** paste a low-res email screenshot as the final master if a higher-resolution file exists.
