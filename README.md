# SwapCircle – Full-stack project

This package combines the existing SwapCircle frontend appearance with a Flask + SQLite backend. The HTML layout/styles are retained; the login form now uses server-side authentication.

## Run on Windows (PowerShell)
1. Extract the ZIP.
2. Open the `swapcircle_project` folder in VS Code.
3. In the VS Code terminal run:

```powershell
py -m pip install -r requirements.txt
py app.py
```

4. Open http://127.0.0.1:5000

SQLite creates `swapcircle.db` automatically. No separate database installation or manual SQL queries are required.

## Included backend functionality
- Registration/login using Werkzeug password hashing and Flask sessions; unique email addresses.
- SQLite persistence for accounts, listings, exchange proposals, reservations and notifications.
- Existing three-person cycle matching, approval/rejection, reservation release and ownership transfer.
- In-app notifications and notification read endpoint.
- Chat message storage and retrieval API (`GET/POST /api/messages`) with user list endpoint.
- Ratings/reviews API restricted to participants of completed exchanges.
- Manual item availability endpoint with reservation protections.
- One-time email-verification/password-reset token workflow. In local demo mode tokens are printed in the Flask terminal; configure an email provider before production.

## Important feature status
- The current frontend's 4- and 5-person match cards are still demonstration data; the existing production matching engine currently creates three-person cycles. Do not present 4/5-person matching as live backend functionality yet.
- Chat, reviews, manual availability and account-token workflows have backend endpoints but the existing visual screens still need their UI wired to those APIs.
- Email delivery is not configured. Token output in the terminal is for local demonstration only.
- The top-right Messages/Notifications panels keep their existing visual presentation; persistent messages/notifications can be loaded through the APIs.
- This is a local development build, not a production-ready public service.

## Main endpoints
`/api/register`, `/api/login`, `/api/logout`, `/api/me`, `/api/items`, `/api/items/<id>/availability`, `/api/matches/scan`, `/api/matches`, `/api/matches/<id>/accept`, `/api/matches/<id>/reject`, `/api/matches/<id>/complete`, `/api/notifications`, `/api/messages`, `/api/users`, `/api/reviews`, `/api/account/request-token`, `/api/account/complete-token`, `/health`.

## Before deployment
Set a strong random `SWAPCIRCLE_SECRET`, enable HTTPS (`SWAPCIRCLE_HTTPS=1`), configure a real email provider, add CSRF protection/rate limiting, and use persistent storage for SQLite and uploads. Never deploy with the development secret.
