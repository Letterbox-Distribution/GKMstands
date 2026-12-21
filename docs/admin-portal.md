# Admin portal

The staff portal lives at `/admin`. It is not linked from the public website.

## Roles

| Role | Who | Access |
|------|-----|--------|
| Super Admin | Internal team | Everything, including users and commission rates |
| Admin | Simon, Chris, Sally, Steve | Clients, stands, availability, all bookings, public requests, all commission |
| Sales Rep | Katie, Matt and other reps | Availability, clients, create bookings, own bookings and own commission |

Passwords are never stored in source. Create the first Super Admin with:

```bash
python -m flask --app app create-user --email you@company.example --role super_admin --name "Super Admin" --generate-password
```

The command prints a one-time password. You can also omit `--generate-password` to be prompted.

Named team accounts can be created from emails supplied at runtime:

```bash
python -m flask --app app seed-team --super-admin-email ... --simon-email ... --katie-email ...
```

or `GKM_SUPER_ADMIN_EMAIL`, `GKM_SIMON_EMAIL`, `GKM_CHRIS_EMAIL`, `GKM_SALLY_EMAIL`, `GKM_STEVE_EMAIL`, `GKM_KATIE_EMAIL`, `GKM_MATT_EMAIL`.

Local placeholder users (`simon@example.invalid` and similar) are created only when `GKM_DEV_SEED=1`:

```bash
GKM_DEV_SEED=1 python -m flask --app app seed-dev-users
```

Set `SECRET_KEY` or `GKM_SECRET_KEY` in production. The app refuses to start without one of those values when `VERCEL`, `FLASK_ENV=production` or `GKM_ENV=production` is set.

## Position names

The public planner still uses Left/Right slot ids. Admin records use the six required names:

| Public slot id | Public label | Admin position |
|----------------|--------------|----------------|
| `top-left` | Top - Left | Top Upper |
| `top-right` | Top - Right | Top Bottom |
| `middle-left` | Middle - Left | Middle Upper |
| `middle-right` | Middle - Right | Middle Bottom |
| `bottom-left` | Bottom - Left | Lower Upper |
| `bottom-right` | Bottom - Right | Lower Bottom |

Left maps to Upper and Right maps to Bottom on each shelf. The bottom shelf is named Lower in the admin portal.

Stands are seeded from `data/venues.json` on first database use as `GKM001` … in fixture order.

## Bookings

A booking occupies one stand position for one or more ISO weeks. `booking_weeks` has a unique constraint on `(stand_id, position, iso_year, iso_week)`. Inserts run in a transaction; a conflict returns an error and books nothing.

Public campaign requests remain a confirmation queue. Admins can convert a request into confirmed bookings from `/admin/requests`.

## Tests

```bash
python -m pytest tests/admin_portal_test.py tests/booking_requests_test.py tests/cache_headers_test.py
```
