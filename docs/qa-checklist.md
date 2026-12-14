# Website QA checklist — GoldKey Edition

Use before any production deploy. Preserve branding and approved marketing copy. Mark each item pass / fail / N/A.

**Environment:** ________________  
**Build / commit:** ________________  
**Tester:** ________________  
**Date:** ________________

---

## Automated (local)

With Flask running on loopback and optional `BASE_URL` set:

| Check | Command | Pass? |
|-------|---------|-------|
| Matching / pricing unit tests | `npm test` | ☐ |
| Recommendations | `npm run test:recommendations` | ☐ |
| Browser smoke | `npm run test:browser` | ☐ |
| Clear first-time / booking flow | `npm run test:flow` | ☐ |
| Hero cold load / lazy | `BASE_URL=http://127.0.0.1:5000 npm run test:hero` | ☐ |
| Entry screen | `npm run test:entry` | ☐ |
| Screen video | `npm run test:video` | ☐ |
| Stand / 3D | `npm run test:stand` | ☐ |
| Map explorer | `npm run test:map` | ☐ |
| Booking API | `npm run test:booking` | ☐ |
| Cache headers | `npm run test:cache` | ☐ |

---

## Desktop layouts (Chrome)

Viewports: **1440×900**, **1920×1080**, **1366×768**

| Check | Pass? |
|-------|-------|
| Entry screen shows GoldKey \| Edition, then hands off to hero | ☐ |
| Instant opening image shows stand clearly before/during WebGL | ☐ |
| Showcase chapters / scroll progress readable; CTA works | ☐ |
| Stand remains fully visible in media stage (not clipped oddly) | ☐ |
| Clients logos load; no broken images | ☐ |
| About + Service sections match approved layout; images lazy-load | ☐ |
| Header sticky; The stand / About / Plan links work | ☐ |
| Footer links work | ☐ |
| No horizontal scrollbar | ☐ |
| `/plan` three-step journey usable | ☐ |

---

## Tablet layouts

Viewports: **768×1024**, **1024×768**

| Check | Pass? |
|-------|-------|
| Showcase copy/media stacking acceptable | ☐ |
| Story sections readable; images not cropped off stand/product | ☐ |
| Booking form fields usable; no overlapping currency/labels | ☐ |
| No horizontal overflow | ☐ |

---

## Mobile layouts

Viewports: **390×844**, **430×932** (and one real device if available)

| Check | Pass? |
|-------|-------|
| Mobile opening WebP used (≤760px) | ☐ |
| Stand visible above chapter chrome | ☐ |
| Pocket buttons / artwork control usable | ☐ |
| Nav not colliding with logo | ☐ |
| Booking steps, map (on demand), review bar usable | ☐ |
| Touch targets ≥ ~40px where interactive | ☐ |

---

## Navigation

| Check | Pass? |
|-------|-------|
| `/` → Plan your campaign → `/plan` | ☐ |
| `/plan` → The stand / About return to homepage anchors | ☐ |
| Skip to content works with keyboard | ☐ |
| `/?view=original` still loads legacy page (if retained) | ☐ |
| External About link opens gkml.co.uk in new tab with `rel` | ☐ |

---

## Forms (booking)

| Check | Pass? |
|-------|-------|
| Campaign type required before continuing | ☐ |
| Location + A5 position selection works | ☐ |
| Over-budget messaging clear; duplicates blocked | ☐ |
| Contact fields validate (name, email, consent) | ☐ |
| Successful submit shows reference; refresh does not double-submit | ☐ |
| Optional artwork accept JPG/PNG/WebP; reject absurd files | ☐ |
| Noscript fallback shows contact email | ☐ |

---

## Accessibility

| Check | Pass? |
|-------|-------|
| Keyboard reach all primary controls | ☐ |
| Focus visible on buttons/links | ☐ |
| Images have meaningful `alt` (or intentional empty where decorative) | ☐ |
| `prefers-reduced-motion`: entry/showcase degrade acceptably | ☐ |
| Colour contrast on primary text/CTAs acceptable | ☐ |
| Form errors announced / associated with fields | ☐ |
| Landmark structure: header, main, footer, nav labels | ☐ |

---

## Image loading & performance

| Check | Pass? |
|-------|-------|
| Hero/opening preloaded; LCP candidate is opening image or stand | ☐ |
| Below-fold editorial images `loading="lazy"` | ☐ |
| No large unexpected layout shift on home load | ☐ |
| WebGL pauses when tab hidden / offscreen | ☐ |
| Clients / planner code not downloaded until needed (home) | ☐ |
| After image replacement: desktop/mobile WebP sizes within budget | ☐ N/A until swap |

Approximate budgets (guidance): opening desktop ≤250 KB, mobile ≤100 KB; avoid multi-MB PNGs on the critical path.

---

## SEO metadata

| Check | Pass? |
|-------|-------|
| Homepage title & description present and accurate | ☐ |
| Booking page distinct title | ☐ |
| Open Graph / Twitter (when implemented) | ☐ N/A until added |
| Canonical / robots / sitemap (when implemented) | ☐ N/A until added |
| Favicon (when real asset added) | ☐ N/A until added |

---

## Browser compatibility

| Browser | Home | Plan | Notes |
|---------|------|------|-------|
| Chrome (latest) | ☐ | ☐ | |
| Safari (latest / iOS) | ☐ | ☐ | WebGL / video |
| Firefox (latest) | ☐ | ☐ | |
| Edge (latest) | ☐ | ☐ | |

---

## Regression guardrails

| Check | Pass? |
|-------|-------|
| Approved marketing copy unchanged unless intentional | ☐ |
| Brand colours / Manrope / logo treatment preserved | ☐ |
| No payment or false “booked” claims introduced | ☐ |
| Demo inventory still labelled if still illustrative | ☐ |

---

## Sign-off

| Role | Name | Sign | Date |
|------|------|------|------|
| Content (Simon / GKM) | | | |
| Technical | | | |
| **Production deploy approved?** | Yes / No | | |

**Reminder:** Do not deploy to production without explicit approval.
