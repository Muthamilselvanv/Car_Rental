# MXDrive Car Rental

FastAPI serves the JSON API and Jinja/JavaScript frontend on one origin. The application entry point is `rental.main:app`. PostgreSQL is the production database. Local SQLite uses a new file under `.rental-dev/`. The original Django sources and database are retained for migration reference and are outside the FastAPI runtime.

## Run locally on Windows using Command Prompt

Use Python 3.12, the version pinned in CI. Python 3.14 can stay installed alongside it. If 3.12 is missing, open Command Prompt and run:

```cmd
winget install --id Python.Python.3.12 -e
```

If WinGet is unavailable, install the Windows 64-bit Python 3.12.10 installer from [python.org](https://www.python.org/downloads/release/python-31210/) and leave the Python launcher enabled. Open a new Command Prompt and check `py -3.12 --version`.

Clone the feature branch, or open Command Prompt in the folder you extracted from that branch's ZIP. If you already have a checkout, preserve your local changes before updating it.

```cmd
git clone --branch feature/car-rental --single-branch https://github.com/Muthamilselvanv/Car_Rental.git
cd Car_Rental
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
if not exist .env copy .env.example .env
.venv\Scripts\python.exe -m alembic upgrade head
.venv\Scripts\python.exe -m rental.seed
.venv\Scripts\python.exe -m uvicorn rental.main:app --host 127.0.0.1 --port 3000
```

SQLite runs without a database server. The local database is `.rental-dev/rental.sqlite3`. Keep `DATABASE_URL=sqlite:///.rental-dev/rental.sqlite3` in `.env` for local testing. The psycopg package is a client library and does not install a PostgreSQL server.

| Page | URL |
|---|---|
| Frontend | http://127.0.0.1:3000/ |
| REST API and OpenAPI schema | http://127.0.0.1:3000/api/v1/cars · http://127.0.0.1:3000/openapi.json |
| Swagger | http://127.0.0.1:3000/docs |
| ReDoc | http://127.0.0.1:3000/redoc |
| Database health | http://127.0.0.1:3000/health |

The demo profiles are for a disposable development database. Customer: `customer@example.com` / `DemoDrive!2026`. Staff: `admin@example.com` / `DemoAdmin!2026`. For a new non-demo deployment, apply migrations and use `python -m rental.admin_cli` to create the initial admin.

## PostgreSQL

For a local container, export a development-only password and start it:

```cmd
set "POSTGRES_PASSWORD=choose-a-local-password"
docker compose up -d --wait
```

Set `DATABASE_URL=postgresql+psycopg://rental:<url-encoded-password>@127.0.0.1:5432/rental` in `.env`. Run `.venv\Scripts\python.exe -m alembic upgrade head` and optionally seed this development database before starting Uvicorn. For hosted PostgreSQL, configure a TLS connection and use a distinct migration identity if possible. Provision the `btree_gist` extension for migration `0002` if the migration identity lacks extension privileges. The service uses SQLAlchemy's connection pool and checks connections before reuse.

For production, set `ENVIRONMENT=production`, provide a stable random `SECRET_KEY`, use the PostgreSQL URI and the public HTTPS origin, and terminate TLS at a reverse proxy. Configure rate limits on login, registration, password reset, contact, and booking, and set request-size, proxy and database time limits. Keep demos, the legacy database, and development secrets out of the deploy artifact. Set up backups, restoration drills, uptime monitoring, and email delivery monitoring before onboarding customers. Historical credentials already committed to Git require rotation independently of these settings.

## Booking rules

- Catalog prices are daily INR rates. All totals are calculated by the server and stored with the daily rate at booking.
- Reservations use pickup-inclusive, return-exclusive calendar dates. Return must be later than pickup and the maximum rental is 90 days. Align the server timezone with the location's business calendar before production. The earlier app accepted time-of-day input and used inconsistent day counts. Those historic values require review before converting.
- Pending and confirmed reservations block their dates. The customer can cancel before the pickup date. Staff can confirm or cancel a pending booking. They can cancel a confirmed booking or complete it on or after the return date. Terminal bookings cannot be reactivated. Staff must resolve stale pending bookings.
- Optional `UPI_ID` and `UPI_NAME` expose a UPI app link on confirmed bookings. Payment verification, settlement and refunds are manual. The admin total displays the booking value of completed rentals.
- Optional SMTP with STARTTLS enables password-reset emails and best-effort booking-status notifications after staff transitions. Configure `SMTP_HOST`, `SMTP_PORT`, `MAIL_FROM`, and credentials as needed. Delivery has no durable retry queue yet. Password-reset tokens expire after 30 minutes and successful reset revokes outstanding challenges and sessions.

## API and architecture

- `rental/db.py` defines settings, sessions, tables and constraints.
- `rental/schemas.py` validates input and shapes account, fleet and category responses.
- `rental/bookings.py` owns pricing and inventory claims.
- `rental/auth.py` handles Argon2 verification, signed sessions and mail delivery.
- `rental/main.py` mounts pages, middleware and `/api/v1`.
- `rental/ui/` contains the responsive frontend and optimized photos from repository assets.
- `migrations/` contains the schema and PostgreSQL overlap exclusion constraint.
- `tests/` contains isolated integration tests.

| Method | Path under /api/v1 |
|---|---|
| POST | `/auth/register`, `/auth/login`, `/auth/logout`, `/auth/reset-request`, `/auth/reset-confirm` |
| GET, PATCH | `/me` |
| GET | `/categories`, `/cars`, `/cars/{id}` |
| POST | `/cars/{id}/quote` |
| GET, POST | `/bookings` |
| POST | `/bookings/{id}/cancel` |
| GET | `/bookings/{id}/payment` |
| POST | `/contact` |
| GET | `/admin/dashboard`, `/admin/cars`, `/admin/customers`, `/admin/bookings`, `/admin/inquiries` |
| POST, PUT | `/admin/cars`, `/admin/cars/{id}`, `/admin/categories`, `/admin/categories/{id}` (POST collection, PUT item) |
| PATCH | `/admin/customers/{id}`, `/admin/bookings/{id}` |

## Plan the legacy data cutover

1. Obtain an authorized read-only snapshot of the actual source database and store it outside the deployment checkout. The Git-tracked SQLite file is independent of the Django MySQL configuration.
2. Export only approved identity/contact fields, vehicles, reservations and inquiries. Exclude plaintext passwords, confirmation fields, login records and password history. Normalize and deduplicate emails and phone records. Require password reset before customers can sign in. Provision staff separately.
3. Create a reviewed mapping for each legacy vehicle and its location, category, transmission, and fuel. Confirm the old visibility flag and retain images separately. Import vehicles before reservations.
4. Match reservations against approved user and vehicle mappings. Review same-day rentals, historical prices, conflicting statuses, and overlaps. The original deployment does not have a reliable payment ledger and does not persist every computed price. Quarantine ambiguous records for staff review.
5. Import validated records into a dedicated PostgreSQL staging database in dependency order. Record source identifiers in the migration manifest and reconcile counts and financial totals. Keep the original data intact.
6. Rehearse a staged cutover and rollback. Freeze legacy writes, take a final snapshot, rerun the rehearsed import, verify a representative set of bookings, and cut over traffic. Keep the old database read-only until the retention decision is approved.

The migration is prepared for a fresh PostgreSQL schema. Legacy data import requires the approved export and reconciliation described above.

## Verify the application

```cmd
.venv\Scripts\python.exe -m pytest -q
```

For a separate PostgreSQL test database, set `APEX_TEST_DATABASE_URL` in Command Prompt before running the same suite.

The default suite provisions temporary SQLite. The optional PostgreSQL suite clears application test tables between cases. Point it only at a disposable, separate database whose name ends in `_test`.

The MXDrive About page artwork and logo were created for this redesign. Vehicle
listing photographs are existing repository assets used by the development
catalog. Confirm commercial publication rights or replace them with
fleet-owned photography before publishing the catalog.
