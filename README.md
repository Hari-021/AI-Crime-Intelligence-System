# AI Crime Intelligence System

An AI-assisted police complaint management prototype built with FastAPI, SQLAlchemy and a
Bootstrap-style frontend. It supports text, voice and image complaints, explainable AI triage,
an officer workflow, an admin command dashboard, an interactive crime map and PDF reports.

> **Academic prototype.** This project uses fictional demonstration data. AI output is advisory,
> is always subject to human review, and never determines guilt or rejects a complaint automatically.
> **For emergencies, contact official emergency services directly.**

---

## Features

| Area | What it does |
|---|---|
| Citizen | Register, file complaints (text, voice, image), track status, edit while pending, download PDF |
| Officer | View assigned cases, review AI analysis, change status, confirm or modify priority with a reason |
| Administrator | Assign complaints, manage users and officers, view statistics, audit log, CSV export |
| AI engine | Category, priority, urgency, summary, keywords, department, missing information |
| Fallback | Works fully offline with a rule-based engine; clearly labelled when active |
| Optional AI | Gemini analysis (with PII redaction), Whisper transcription, EasyOCR text extraction |
| Map | Leaflet + OpenStreetMap. Exact markers for staff; anonymised area counts for everyone else |
| Security | bcrypt hashing, JWT, role-based access, ownership checks, upload signature validation, rate limiting, audit logs |

---

## Quick start: Windows

These steps assume Python 3.11 or newer from [python.org](https://www.python.org/downloads/).
Tick **"Add python.exe to PATH"** during installation.

Open **PowerShell** in the project folder (the folder that contains `backend` and `frontend`):

```powershell
# 1. Create and activate a virtual environment
py -m venv .venv
.venv\Scripts\Activate.ps1

# If PowerShell blocks activation, run this once and try again:
#   Set-ExecutionPolicy -Scope CurrentUser RemoteSigned

# 2. Install the required packages
pip install -r backend\requirements.txt

# 3. (Optional) copy the environment template
copy .env.example .env

# 4. Start the application
python -m uvicorn backend.main:app --reload
```

Then open:

- Application: <http://127.0.0.1:8000>
- Interactive API documentation (Swagger): <http://127.0.0.1:8000/docs>

On first start the database (`backend/cis.db`) is created and filled with demo data automatically.

### Optional AI extras (Windows)

Speech-to-text and image text extraction are optional because PyTorch is large.

```powershell
pip install opencv-python-headless easyocr
pip install openai-whisper        # requires ffmpeg on PATH
```

Without these, the voice and OCR endpoints return a clear message and citizens can type the text manually.

### Quick start: macOS and Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
python -m uvicorn backend.main:app --reload
```

---

## Demo accounts (fictional)

| Role | Email | Password |
|---|---|---|
| Administrator | admin@cis.demo | Admin@12345 |
| Police officer | officer@cis.demo | Officer@12345 |
| Citizen | citizen@cis.demo | Citizen@12345 |

Additional demo residents use `resident1@cis.demo` to `resident5@cis.demo` with password `Resident@12345`.
A second officer, `officer2@cis.demo` (password `Officer@12345`), is available for assignment tests.

The seed data contains 50 complaints across Kukatpally, Madhapur, Gachibowli, Ameerpet, Secunderabad,
Miyapur, Kondapur, Begumpet, Uppal and Kompally, with varied categories, priorities, dates and statuses.

---

## Complaint workflow

```
Submitted → AI Analysis → Pending Review → Assigned → Under Investigation → Resolved → Closed
```

- Each complaint gets a unique ID such as `CIS-2026-0001`.
- Every status change is recorded in status history, the audit log and the citizen's notifications.
- An administrator assigns complaints to officers. Officers cannot assign themselves.
- Only forward transitions allowed by the workflow are accepted; invalid moves return HTTP 409.

---

## Configuration

Settings are read from environment variables with the `CIS_` prefix, or from a `.env` file in the project root.
See `.env.example` for all options.

| Variable | Purpose |
|---|---|
| `CIS_SECRET_KEY` | Signs JWT tokens. Set a long random value for anything beyond a local demo. |
| `CIS_DATABASE_URL` | SQLite by default. PostgreSQL is supported through SQLAlchemy (`postgresql+psycopg2://...`). |
| `CIS_GEMINI_API_KEY` | Enables Gemini analysis. When unset or failing, the offline engine is used automatically. |
| `CIS_MAX_UPLOAD_MB` | Upload size limit (default 10). |
| `CIS_RATE_LIMIT_PER_MINUTE` | Requests per minute per client IP on authentication endpoints. |

Gemini requests send the complaint text only after phone numbers, email addresses and long ID-like numbers
are replaced with placeholders. No API key is ever sent to the browser.

---

## API overview

Full, interactive documentation is at `/docs`. Main endpoint groups:

| Group | Endpoints |
|---|---|
| Authentication | `POST /api/auth/register`, `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/profile`, `PATCH /api/auth/profile`, `POST /api/auth/change-password` |
| Complaints | `POST /api/complaints`, `GET /api/complaints`, `GET /api/complaints/{id}`, `PUT /api/complaints/{id}`, `PATCH /api/complaints/{id}/status`, `PATCH /api/complaints/{id}/assign`, `PATCH /api/complaints/{id}/priority`, `POST /api/complaints/{id}/evidence` |
| AI services | `POST /api/ai/analyze`, `POST /api/ai/classify`, `POST /api/ai/transcribe`, `POST /api/ai/extract-image` |
| Dashboard | `GET /api/dashboard/statistics`, `GET /api/dashboard/trends`, `GET /api/dashboard/categories`, `GET /api/dashboard/map` |
| Reports | `GET /api/reports/{id}/pdf`, `GET /api/reports/export` |
| Administration | `GET /api/admin/users`, `GET /api/admin/officers`, `POST /api/admin/officers`, `PATCH /api/admin/users/{id}/active`, `PATCH /api/admin/users/{id}/role`, `GET /api/admin/audit-logs` |
| Notifications | `GET /api/notifications`, `PATCH /api/notifications/{id}/read` |
| System | `GET /api/health` |

Authenticated requests send `Authorization: Bearer <token>`. Validation errors return HTTP 422 with a list of
field-level messages.

---

## AI behaviour and explainability

The offline engine:

1. Classifies the text into one of the twelve categories by whole-word keyword matching, scoring multi-word phrases higher.
2. Sets priority from **circumstances**, not category alone:
   - **Critical** for immediate danger to life, ongoing violence or an active emergency.
   - **High** for serious physical harm, serious threats or an urgent missing-person report.
   - **Medium** for non-emergency theft, fraud, property damage or cybercrime.
   - **Low** for general or non-urgent matters.
3. Explains every decision in `priority_reason`.
4. Lists missing details in `missing_information`, and never invents values. Empty lists are returned when nothing is missing.

Every AI result includes `engine`, `fallback_active` and `human_review_required`. Officers can override the priority
through `PATCH /api/complaints/{id}/priority`, and the override is recorded with the officer's reason.

The engine deliberately does not use facial recognition, demographic profiling or individual crime prediction.

---

## Security and privacy

- Passwords are hashed with bcrypt. Tokens are signed JWTs with an expiry.
- Role-based access is enforced on the server. Citizens see only their own complaints, officers see only assigned
  complaints, and administrators see everything. Unauthorised records return HTTP 404 so their existence is not revealed.
- Uploads are validated by their file signature, not just the declared type, and stored under random names outside
  the public web root.
- Exact coordinates are returned only to officers and administrators. Other users receive aggregated area counts.
- Security headers (CSP, `X-Frame-Options`, `X-Content-Type-Options`) are set on every response.
- Login attempts are rate limited per IP address.

---

## Running the tests

```powershell
pip install pytest
python -m pytest tests -q
```

The tests use a temporary database and upload folder, so they never touch demo data. Current coverage includes
authentication, the complete assign-investigate-resolve-close workflow, access control, PDF and evidence handling,
dashboard consistency with the database, map privacy, AI fallback and PII redaction.

---

## Project structure

```
AI-Crime-Intelligence-System/
├── backend/
│   ├── main.py              FastAPI application and routers
│   ├── config.py            Settings from environment variables
│   ├── database.py          SQLAlchemy engine and sessions
│   ├── models.py            ORM tables
│   ├── schemas.py           Pydantic request and response models
│   ├── security.py          Hashing, JWT, role dependencies
│   ├── routes/              auth, complaints, ai, dashboard, reports, admin
│   ├── services/            analysis, priority engine, Gemini, OCR/speech, PDF, geocoding, seed data
│   ├── uploads/             Private evidence storage (created at runtime)
│   └── requirements.txt
├── frontend/                HTML pages, css/style.css, js/app.js, js/complaint-form.js
├── tests/                   Automated tests
├── .env.example
├── .gitignore
└── README.md
```

---

## Known limitations

- **Prototype scope.** Not intended for live policing. The data is fictional and the outputs are not a substitute
  for professional judgement.
- **Frontend session storage.** The JWT is kept in the browser's local storage, which is acceptable for a demo but
  would need HTTP-only cookies in production.
- **Logout** records the event and the client discards its token. Tokens remain valid until they expire, because
  the server does not keep a revocation list.
- **Rate limiting** is held in memory for a single process. A production deployment would use Redis or the
  gateway's limiter.
- **Speech and OCR** have not been verified with Whisper or EasyOCR installed in this environment. Telugu and Hindi
  transcription depend on the Whisper model's language support.
- **Gemini** has not been tested with a live key. The prompt, response validation and fallback path are tested.
- **Heatmap** visualisation is not implemented; the map uses markers and area circles.
- **Date-range filters** are available on the crime map only. The analytics page uses current totals and a fixed 12-month trend.
- **Geocoding** uses the public OpenStreetMap Nominatim service, which is rate limited. Results are cached in memory.
  Citizens can also pin a point on the map.
- **SQLite** is the default. Concurrent heavy writes should move to PostgreSQL.
- **Evidence viewing.** Uploaded images are stored privately but there is no in-app image viewer yet; staff see the
  evidence list only.
