# SwapCircle – Three-Way Item Exchange Platform

## Abstract
SwapCircle is a web-based, cashless item exchange platform that helps people reuse items through directed three-person exchange cycles. A member publishes an item and describes the item they want in return. The matching engine looks for three distinct members A, B and C such that A wants B's item, B wants C's item, and C wants A's item. A valid cycle becomes an exchange proposal. All three participants must approve it before it can be completed. Items are reserved while a proposal is pending, and a rejection cancels the proposal and releases the reservations. On completion, ownership is transferred and the transaction is retained in exchange history.

## Problem Statement
Many usable personal items remain unused because owners cannot easily find a direct one-to-one trading partner. A conventional marketplace often assumes a cash purchase, while a direct barter can fail when two people do not want each other's items. SwapCircle addresses this by identifying a three-person cycle in which each member receives an item requested from another member, with explicit approval and database-backed reservation controls.

## Objectives
- Provide account registration, login and session-based access.
- Let members create, edit and remove eligible item listings.
- Search and filter available listings.
- Detect valid three-person directed exchange cycles.
- Obtain an individual accept/reject decision from all three participants.
- Prevent an item from being reserved by multiple active exchanges.
- Cancel rejected proposals and release their reservations.
- Transfer item ownership after all participants approve and one participant confirms completion.
- Store in-app notifications and exchange history.
- Provide a responsive interface and a deployable Flask application.

## Module Descriptions
1. **Authentication:** registration, login, logout and password hashing.
2. **Item management:** listing creation, editing, soft deletion, category/condition validation and optional image upload.
3. **Marketplace:** browse available listings and filter by title, category and condition.
4. **Three-way matching:** compares normalized item names against each owner's requested item and builds directed cycles with three distinct owners.
5. **Approval and reservation:** stores each participant's response, reserves all three items, and prevents duplicate active reservations.
6. **Cancellation and completion:** rejection cancels a pending proposal; unanimous acceptance enables completion and ownership transfer.
7. **Notifications and history:** records exchange events for each participant and displays completed/cancelled proposals.
8. **Administration/deployment support:** environment-based configuration, health endpoint and demo data seeder.

## System Architecture
The application uses a three-layer structure:
- **Presentation layer:** responsive HTML, CSS and vanilla JavaScript in `templates/index.html`.
- **Application layer:** Flask routes and business logic in `app.py`, including authentication, validation, matching and workflow transitions.
- **Data layer:** SQLite tables, constraints and indexes. SQLite transactions serialize write workflows; a partial unique index enforces one active reservation per item.

Browser requests use JSON endpoints under `/api`. Session cookies identify the signed-in member. The same-origin frontend calls the Flask API, and Flask reads/writes the SQLite database.

## Algorithm Explanation
Each available listing has an owner, item name and desired item text. Text is normalized to lowercase alphanumeric words to make capitalization and punctuation differences irrelevant. Available items are grouped by owner. The algorithm iterates combinations of three distinct owners and tests the directed conditions:
- A's desired text equals B's item name.
- B's desired text equals C's item name.
- C's desired text equals A's item name.

If all conditions hold, the cycle is valid. The scan runs inside `BEGIN IMMEDIATE`, creates one pending exchange and its three participant rows, and conditionally changes all three item statuses from `AVAILABLE` to `RESERVED`. A partial unique index on active reservation rows prevents a second active reservation for the same item. Candidate cycles are greedily selected without reusing an item in the same scan.

**Complexity:** if there are U owners and each owner has at most I available items, the straightforward search is bounded by O(U³ × I³) in the worst case. This is appropriate for a small academic demonstration; indexing by normalized desired item and owner would improve scalability.

## Database Description
- `users`: member identity, unique email and password hash.
- `items`: listing owner, description, category, condition, image and availability state.
- `wanted_items`: desired item text associated with a listing and its owner.
- `exchanges`: one proposed cycle, state and completion timestamp.
- `exchange_participants`: three members, their offered/received items and approval/rejection timestamps.
- `item_reservations`: reservation lifecycle; `released_at IS NULL` denotes active reservation.
- `notifications`: per-user in-app messages, read state and creation time.

Foreign keys are enabled. Unique constraints prevent duplicate accounts and duplicate participant/item entries within an exchange. The partial unique reservation index prevents overlapping active reservations.

## Workflow States
- `PENDING_ACCEPTANCE`: awaiting participant decisions; items reserved.
- `ACCEPTED`: all three accepted; items remain reserved until completion.
- `CANCELLED`: a participant rejected; reservations released.
- `COMPLETED`: represented by `completed_at` being non-null and exposed as `COMPLETED` by the API. The stored `status` remains `ACCEPTED` for compatibility with older databases whose status CHECK constraint predates the `COMPLETED` value.

## Testing Results and Verification Record
The release verification performed in this build includes Python syntax compilation, JavaScript syntax validation with Node.js, database schema/constraint smoke tests, matching-cycle tests, and static route/element checks. The SQLite smoke test verifies the active-reservation uniqueness rule, three-acceptance transition, rejection/release behavior and ownership-transfer mapping.

**Limitation:** Flask is not installed in the build environment and package installation could not be completed because external package access was unavailable. Therefore live Flask test-client/API integration tests and browser-based end-to-end tests have not been executed in this environment. Run the full checks after installing `requirements.txt` on the target machine. This document intentionally does not claim those unrun tests passed.

## Future Enhancements
- Replace exact item-title matching with aliases, tags, fuzzy matching and user-defined categories.
- Add a cycle-optimization algorithm to maximize the number of simultaneous matches.
- Require all three participants to confirm physical handover before completion.
- Add email/SMS/push notifications, chat and exchange scheduling.
- Add moderation, reporting, image scanning and item ownership verification.
- Add PostgreSQL for multi-instance production deployments and object storage for images.
- Add automated pytest/API/browser tests, CI/CD, audit logs and role-based administration.

## Local Run Instructions
From the `swapcircle_project` folder:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
py -m pip install --upgrade pip
py -m pip install -r requirements.txt
py app.py
```

Open `http://127.0.0.1:5000`. The SQLite database is created automatically. To load the demonstration accounts and cycle, run `py seed_demo.py` once. All demo accounts use password `SwapCircleDemo123!`:
- `alice@swapcircle.demo`
- `bob@swapcircle.demo`
- `charlie@swapcircle.demo`

Use a different browser/incognito session for each participant when testing the three approvals.

## Deployment (Render)
1. Push the project folder to a Git repository.
2. Create a new **Web Service** on Render and connect the repository.
3. Set the root directory to `SwapCircle_FullStack_Project/swapcircle_project` if the repository contains the outer folder; otherwise leave it blank.
4. Build command: `pip install -r requirements.txt`.
5. Start command: `gunicorn app:app --workers 2 --threads 4 --timeout 60 --bind 0.0.0.0:$PORT`.
6. Add environment variable `SWAPCIRCLE_SECRET` with a long random secret. Set `SWAPCIRCLE_HTTPS=1` when HTTPS is enabled.
7. Configure a persistent disk and set `SWAPCIRCLE_DB_PATH` to a file path on that disk. SQLite data and uploaded images are local files; ephemeral hosting filesystems will lose them on restart/redeploy. Mount persistent storage for both database and `static/uploads`, or migrate to managed PostgreSQL/object storage for production.
8. Deploy and check `/health` for a database connectivity response.

Do not enable Flask debug mode in production. Do not deploy the demonstration password as a real account; remove demo users or change their passwords before public launch. Use HTTPS, backups, persistent storage and an appropriate database for multi-instance scaling.
