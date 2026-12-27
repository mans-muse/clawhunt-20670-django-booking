# Task: Django + Postgres interface integration — lab equipment reservations

## Background
A lab equipment reservation service (Django + PostgreSQL) has interface-contract
defects found during integration testing. `workspace/` is the broken starting
point; fix it so the contract below holds. `solution/` is the reference fix
(same layout, diffable). Auth is demo header auth (`X-User`, `X-Role: admin|user`)
so the exercise needs no private accounts.

## Contract (public HTTP API, JSON)
- `POST /api/equipment {code,name}` → 201; duplicate code → 409 `EQUIPMENT_CODE_TAKEN`.
- `GET /api/equipment` → `{items:[{code,name,status}]}`.
- `POST /api/reservations {equipment_code,applicant,start,end}` (ISO-8601) → 201
  `pending`. Overlap with a `pending`/`approved` reservation → 409
  `RESERVATION_CONFLICT`. Intervals are half-open `[start,end)`: a slot starting
  exactly when another ends is allowed. `end<=start` → 400; unknown equipment → 404.
  Concurrent requests for the same slot: exactly one succeeds.
- `POST /api/reservations/{id}/approve|reject` — admin only (else 403), only from
  `pending` (else 409 `INVALID_STATE`).
- `POST /api/reservations/{id}/cancel` — owner or admin only (else 403), only from
  `pending`/`approved`; a cancelled slot becomes bookable again.
- `GET /api/reservations?equipment=&status=&date=&page=&page_size=` →
  `{total,page,page_size,items}`; pages are disjoint and complete.
- `GET /api/audit` — admin only; every lifecycle transition is audit-logged.
- Errors: `{error:{code,message}}` with the codes above.

## Known defects in workspace/ (reproduce first)
1. Closed-interval overlap + cancelled/rejected reservations still block slots.
2. Missing admin check on approve/reject.
3. Pagination off-by-one (page 1 returns the second page).

## Out of scope
Real auth/SSO, payments, notifications, frontend. No production data; all data synthetic.
