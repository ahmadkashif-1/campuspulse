# CampusPulse School Edition

CampusPulse is a multi-tenant school operations starter for K-12 schools. It includes a FastAPI backend, SQLAlchemy 2 models, bearer-token authentication, role checks, a mobile-first role-based school dashboard, and a resettable international demo showcase.

Released under the [MIT License](./LICENSE).

**GitHub:** [ahmadkashif-1/campuspulse](https://github.com/ahmadkashif-1/campuspulse)

## Project Attribution

Built by Ahmad Kashif with assistance from AI coding agents. AI tools supported software development and documentation; project direction and final decisions are Ahmad Kashif's.

## Deploy for Your School (DIY or Done-For-You)

Any school can clone this repository and run CampusPulse locally or deploy it to a cloud host. Use the built-in CSV templates to upload existing student and teacher lists, then customize the school profile and workflows for your campus.

School owners or principals can request custom branding, WhatsApp Cloud API setup, full campus onboarding, security upgrades, and frontend enhancements through [Ahmad Kashif's LinkedIn](https://pk.linkedin.com/in/ahmad-kashif-dev1).

The included Render configuration starts the app and seeds demo accounts on first startup when the database is empty. For a live school deployment, configure a persistent PostgreSQL database and your own secrets/API credentials in the host dashboard. Render's free web service does not provide persistent local disk storage, so its default SQLite demo data can be lost when the service restarts or redeploys.

## Requirements

- Python 3.11 or newer
- No external database or API credentials are required for local development.

## Start locally

From the repository root in PowerShell:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
uvicorn backend.app.main:app --reload
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000) for the demo UI and [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs) for the API.

The default database is `sqlite:///./campuspulse.db`. `.env` is loaded automatically. A blank `DATABASE_URL` uses the SQLite default; to use PostgreSQL, set it to a SQLAlchemy URL such as `postgresql+psycopg://user:password@host/database` and install the `psycopg[binary]` driver. The existing models use portable SQLAlchemy types and constraints.

### Demo accounts

Use the one-click role buttons in the UI or call `POST /api/v1/auth/demo-login` with `{"role":"PRINCIPAL"}`, `{"role":"TEACHER"}`, or `{"role":"PARENT"}`. Demo passwords for the regular login form are `campuspulse-demo`; demo emails are:

- `principal@campuspulse.pk`
- `senior.teacher@campuspulse.pk`
- `parent@campuspulse.pk`

Demo accounts and seed data are for local evaluation. Replace demo credentials, set a strong `SECRET_KEY`, and configure HTTPS and operational controls before a real deployment. In production, set `APP_ENV=production`; the application refuses to start with its development signing key.

On first startup, an empty database is automatically populated with the Horizon International Academy demo. The seed command (`python scripts\seed_demo.py`) can also restore the showcase data. A signed-in demo Principal can use **Reset Demo** in the top navigation, or call `POST /api/v1/demo/reset`, to clear that tenant's activity and restore the clean demo dataset. The reset replaces its users, so the interface signs the Principal back in automatically.

Generate the ten-slide executive pitch deck with:

```powershell
python scripts\generate_pitch_deck.py
```

The deck is written to `CampusPulse_Executive_Pitch.pptx` in the repository root.

## Configuration

| Variable | Local behavior |
| --- | --- |
| `DATABASE_URL` | Blank means `sqlite:///./campuspulse.db` |
| `GROQ_API_KEY` | Optional; enables Groq Llama 3.3 message drafting |
| `WHATSAPP_API_TOKEN` | Optional; enables Meta WhatsApp Cloud delivery |
| `WHATSAPP_PHONE_NUMBER_ID` | Required with a Cloud API token |
| `WHATSAPP_GRAPH_API_VERSION` | Defaults to `v22.0` |
| `SECRET_KEY` | Development signing key by default; required for production |
| `APP_ENV` | Defaults to `development` |
| `ACCESS_TOKEN_MINUTES` | Defaults to 60 |

## Tests

```powershell
python -m pytest
```

The tests use isolated temporary SQLite databases and do not modify the demo database.

## Phase 2 workflows

The versioned workflow endpoints require bearer authentication:

| Endpoint | Allowed role |
| --- | --- |
| `POST /api/v1/proxies/mark-teacher-absent` | Principal |
| `GET /api/v1/proxies?date=YYYY-MM-DD&status=PENDING_APPROVAL` | Principal, Teacher |
| `POST /api/v1/attendance/bulk` | Principal, Teacher |
| `GET /api/v1/attendance/classroom/{classroom_id}?date=YYYY-MM-DD` | Principal, Teacher |
| `POST /api/v1/campaigns/ptm` | Principal |
| `POST /api/v1/campaigns/fee-reminders` | Principal |

Attendance bulk requests include every student in the classroom exactly once. Re-submitting the same date updates records, and absence messages are drafted once into the approval queue. Proxy plans account for recurring timetable conflicts, existing pending/approved assignments, daily workloads, subject fit, wing eligibility, and teacher ratings; assignments and notices require approval and are not sent automatically.

With `GROQ_API_KEY` blank, all four WhatsApp draft types use deterministic offline templates. If a key is configured, drafts use Groq's Llama 3.3 chat-completions API; upstream errors are reported rather than silently replaced with template content. PTM and fee campaigns create approval-queue drafts only.

The attendance workflow permits a principal to submit attendance, so `marked_by_teacher_id` is nullable for principal-entered records. On startup, the application migrates this column and Phase 3 action-queue linkage/receipt fields for existing SQLite or PostgreSQL databases while preserving existing records.

## Phase 3 approvals and live views

| Endpoint | Allowed role |
| --- | --- |
| `GET /api/v1/actions?status=PENDING_APPROVAL&action_type=ABSENCE_ALERT` | Principal; teachers see only their own proxy notices |
| `POST /api/v1/actions/{action_id}/approve` | Principal |
| `POST /api/v1/actions/{action_id}/dismiss` | Principal |
| `POST /api/v1/actions/bulk-approve` | Principal; optional `{"action_ids":[...]}` approves selected items, no body approves all pending |
| `POST /api/v1/proxies/{proxy_id}/approve` | Principal |
| `POST /api/v1/proxies/{proxy_id}/reject` | Principal; optional `{"replacement_teacher_id":123}` creates a replacement pending approval |
| `GET /api/v1/teacher/my-workspace` | Teacher |
| `GET /api/v1/parent/my-dashboard` | Parent |
| `GET /api/v1/timetable/live?date=YYYY-MM-DD` | Principal, Teacher, Parent |

Approving an action can include `{"message_body":"Edited message"}`. Successful sends set the action to `SENT` and persist its timestamp, provider, delivery status, and provider message ID. `GET /api/v1/actions?status=SENT` is the sent-message outbox. With blank WhatsApp credentials it returns sandbox receipts (`DELIVERED_SANDBOX`, `wamid.demo...`) without network delivery. With credentials configured, the Meta API's accepted message ID is stored; delivery confirmation webhooks are not part of this phase.

Approving a proxy also dispatches its linked teacher notice; rejecting it dismisses a still-pending notice. An optional replacement is created as a new pending proxy after checking availability and workload. The live timetable overlays approved proxies only. Parent attendance percentages count both `PRESENT` and `LATE` as attended.

## Phase 4 school dashboard

The root page is a zero-build frontend served by FastAPI from `frontend/`. Sign in with the one-click Principal, Senior Teacher, or Parent buttons to switch between the command center, teacher attendance workspace, and family portal. The Principal view includes staff pulse and proxy recommendations, editable approval drafts and sent-message receipts, the live timetable, and PTM/fee campaign controls. The teacher view includes today's schedule and classroom attendance; the parent view shows linked students, attendance history, fee status, and sent notifications.

The Principal KPI and roster data are available at `GET /api/v1/principal/command-center?date=YYYY-MM-DD`. The interface uses same-origin API requests and needs no Node.js build step or external frontend service.

The Principal workspace opens on an operational overview with attendance status charts, follow-up alerts, and shortcuts into core work. Its attendance register can be submitted for any school classroom; absence drafts remain in the approval queue until reviewed. The attendance chart supports 7-, 14-, and 30-day views and exports the selected range as CSV. `GET /api/v1/principal/attendance-trend?date=YYYY-MM-DD&days=7` returns school-scoped daily present, late, and absent counts; `days` may be 7, 14, or 30. Unmarked days remain empty and are never treated as zero-attendance days.

### Monthly attendance statistics

The Principal workspace includes a **Monthly attendance** tab with a month selector and separate student and teacher percentages. `GET /api/v1/principal/attendance-statistics?month=YYYY-MM` is Principal-only. Student rates use submitted student-day records, counting `PRESENT` and `LATE` as attended. Teacher rates use active teachers across weekdays elapsed in the selected month; dates marked absent through the proxy workflow reduce the rate, while unmarked weekdays are assumed present. The teacher report is not holiday-aware, and older months have only the teacher absences recorded by this version.

## Phase 5 onboarding and white-label settings

Principals can update school name, city, tagline, principal name, logo URL, and the school's default WhatsApp language in the School Branding tab. Branding columns are added idempotently at startup for existing SQLite and PostgreSQL databases; existing schools default to English.

| Endpoint | Purpose |
| --- | --- |
| `GET /api/v1/school/settings` | Read the authenticated user's school branding |
| `PUT /api/v1/school/settings` | Update branding (Principal only) |
| `GET /api/v1/imports/templates/students` | Download the student CSV template (Principal only) |
| `POST /api/v1/imports/students` | Import/upsert students, classrooms, and parent accounts |
| `GET /api/v1/imports/templates/teachers` | Download the teacher CSV template (Principal only) |
| `POST /api/v1/imports/teachers` | Import/upsert teacher accounts and profiles |

CSV uploads are UTF-8 and limited to 5 MB. Results include created and updated counts plus row-numbered validation errors; valid rows still import when other rows are invalid. New parent accounts use a non-deliverable `campuspulse.invalid` email derived from their WhatsApp number because the student template does not collect parent email. New imported accounts receive an unshared random password hash; arrange account credentials through your school's identity onboarding before enabling sign-in.

WhatsApp drafts support `ENGLISH`, `ROMAN_URDU`, and `BILINGUAL`. PTM and fee campaign requests may include a `language`; when omitted, they use the school's default. Attendance alerts and proxy notices also use that default. The dashboard exposes the same choice in the campaign controls. The `python-multipart` package is installed through `requirements.txt` to support file uploads.
