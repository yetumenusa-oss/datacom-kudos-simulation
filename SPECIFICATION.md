# Employee Kudos: requirements and technical design

## Requirements

* An authenticated employee can choose another employee from the directory, enter a short appreciation, and post it. The sender is the active user; identity is never taken from the submission.
* The employee dashboard shows the latest 30 visible messages, newest first, including sender, recipient, message, and time. "Public" means shared inside the employee portal, not exposed to anonymous visitors.
* An administrator can hide inappropriate kudos or permanently delete it. Hiding removes it from the employee feed but preserves it in the administrator's moderation view. The administrator role is checked on the server for both actions; ordinary employees do not see moderation controls.
* Reject missing, unknown, and self recipients, as well as whitespace-only or over-280-character messages. Trim surrounding whitespace before saving and display messages as plain text.
* Preserve entries and visibility across application restarts.

## Technical design

* A small WSGI application renders the dashboard and handles form posts; SQLite persists employees and kudos. No third-party runtime packages or external APIs are required.
* `employee(id, username, name, role)` holds the directory. `kudos(id, sender_id, recipient_id, message, is_visible BOOLEAN NOT NULL DEFAULT TRUE, created_at)` references two valid employees. The database constrains sender and recipient to differ, enforces message length, and indexes visibility and newest-first order.
* `GET /` displays sign-in or the dashboard. `POST /kudos` creates an entry; `POST /hide` and `POST /delete` are administrator-only; `POST /logout` clears the session. Successful writes redirect back to the dashboard.
* The server derives identity from expiring opaque sessions, reads the role from SQLite, verifies a per-session write token, uses bound SQL parameters, and escapes output. Local sign-in uses only synthetic demo accounts; integrate an employee identity provider, HTTPS, and durable sessions before any production deployment.
* Acceptance verification covers internal visibility, persistence, escaped text, role restrictions, hidden-versus-deleted records, input limits, and session/token enforcement.

## Implementation plan and acceptance

1. Create the employee directory and relationships, then add the visibility field and feed index.
2. Add sign-in, session expiry, and request validation before enabling write routes. An employee must not be able to select themselves or post as another user.
3. Build the recipient picker, short-message form, and date-ordered dashboard. A phone-width viewport must allow entry without horizontal scrolling.
4. Add the administrator moderation view and hide/delete handlers. Hide must keep the row; delete must remove it. For a production portal, record moderator identity, timestamp and reason in a separate audit table, particularly for deletion.
5. Run integration tests for staff and administrator roles, bad input, script-like text, and persistence. Test both desktop and mobile layouts before production deployment.

The demo renders the latest 30 messages and does not cache staff data. If the portal expands, use keyset pagination on the indexed record ID and collect aggregate performance data. For abuse prevention in production, apply a per-employee rate limit and a time-scoped idempotency key for duplicate submissions; never block two legitimate colleagues from writing the same message. Return validation errors without echoing unsafe markup. Log operational failure and moderation identifiers, not session tokens or message bodies. Run behind an approved identity provider and HTTPS, with backed-up storage and a reviewable retention policy.
