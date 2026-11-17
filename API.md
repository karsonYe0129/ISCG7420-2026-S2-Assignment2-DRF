# API reference

Base URL: `/api`. JSON request/response bodies. For protected endpoints send
`Authorization: Token YOUR_TOKEN`. React keeps the token in sessionStorage for the
current browser tab. Use HTTPS outside local development. Logout revokes the token.
Invalid/missing tokens return 401; insufficient role returns 403; another patient's
booking is not disclosed and returns 404. Validation and booking conflicts return 400.

| Endpoint | Method | Access and behaviour |
| --- | --- | --- |
| `/health/` | GET | Public liveness check |
| `/auth/register/` | POST | Public; username, password, first_name, last_name, email; always creates a patient |
| `/auth/login/` | POST | Public; username/password; returns token and user |
| `/auth/me/` | GET | Current authenticated user |
| `/auth/logout/` | POST | Revoke current token; 204 |
| `/doctors/` | GET | Public active doctors; staff sees inactive profiles too |
| `/doctors/` | POST | Staff creates name, speciality, bio, is_active |
| `/doctors/{id}/` | GET, PATCH, DELETE | Readable profile; staff writes/deletes; history prevents deletion |
| `/slots/` | GET | Public future, active, unbooked slots; staff sees all |
| `/slots/?available=true&doctor=1&date=2026-12-01` | GET | Optional filters; times in Pacific/Auckland |
| `/slots/` | POST | Staff: doctor, date, start_time, end_time, is_active |
| `/slots/{id}/` | GET, PATCH, DELETE | Staff modifies slots with no booking history |
| `/appointments/` | GET | Patients see own bookings; staff sees all |
| `/appointments/` | POST | Authenticated booking: `{"appointment": SLOT_ID}`; server sets owner/status |
| `/appointments/{id}/` | GET, PATCH | Own booking or staff; PATCH appointment to a new slot |
| `/appointments/{id}/cancel/` | POST | Own future confirmed booking or staff; releases slot, preserves history |
| `/patients/` | GET | Staff lists patient accounts only |
| `/patients/{id}/` | GET, PATCH | Staff changes name/email/is_active; cannot promote to staff |

Booking creation returns 201 with `booking` and a confirmation `message`.
Other list endpoints return arrays. Errors use DRF field arrays or `detail` messages.
Staff tokens are created through the same login flow as patient tokens.
Inactive accounts cannot authenticate. Deactivation also deletes existing tokens.

## Integrity and concurrency

The original partial unique constraint `unique_confirmed_booking_per_slot`
prevents two confirmed bookings for one slot, including when requests race.
Booking and rescheduling run in atomic transactions. The target slot is locked on
PostgreSQL, availability is checked again, and uniqueness errors become readable
validation responses. A failed reschedule does not release the original slot.

Staff slot creation locks the doctor before checking for overlapping time ranges.
Slot edits and deletion protect booking history. Doctor deletion locks the doctor
and its slots before removing an unbooked profile. SQLite remains suitable for local
functional tests; it does not provide PostgreSQL row-lock semantics.

## Known scope limits

Confirmation is shown in the portal; email/SMS delivery is not implemented or claimed.
No real patient medical data is needed. DRF's built-in tokens are long-lived until
logout/deactivation and are shared across sessions for a user. This is a coursework
implementation, not a production clinical records service. A production system would
need a separate review of token lifecycle, audit logging, data retention and recovery.
