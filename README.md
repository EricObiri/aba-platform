# Aba Transport platform

Booking, dispatch and driver platform for Aba Transport's non-emergency medical transport in Ghana.
This repository holds the API (`backend/`), the staff web app (`web/`), and deploy scripts (`deploy/`).

**MVP slice 1: admin and dispatch panel.** It covers:

- **Rider registry.** Riders are looked up by phone, caregiver phone, NHIS number or name. Caregivers who handle booking get the messages and codes.
- **Booking console.** The rider's details are prefilled. Outbound and return legs are booked together, with the mobility options, a companion, and a fare estimate.
- **Booking rules, all editable in Settings:**
  - pickup at least 4 hours ahead, at most 7 days (14 for recurring rides);
  - pickups between 09:00 and 23:00 Accra time;
  - one companion;
  - free cancellation up to 4 hours before pickup, full fare after that.
- **Dispatch.**
  - A queue with Pending, Needs info, On the board, Today, In progress and Exceptions tabs.
  - A live vehicle map.
  - Confirmation posts both legs to the driver board and texts the 6-digit pickup codes, which are stored only as hashes.
  - Staff are alerted when a ride is unclaimed 24 hours before pickup, or 30 minutes after a short-notice confirmation.
  - Assigning a driver checks vehicle capability (wheelchair, stretcher, oxygen), seats and overlapping rides. Overrides are recorded.
  - Every change is written to an audit history.
- **Ride lifecycle on the server.** Driver claims are "first claim wins" and can't double-book. The ride moves through arrival, code verification (with an attempt limit), completion and no-show. The driver app in the next slice calls these same functions.
- **Fares.** Versioned rate cards per region (base + per km + per minute + mobility surcharges + minimum). A fare is fixed at confirmation, and overrides are recorded with a reason. Distance comes from the Google Routes API when a key is set, and from an estimate otherwise.
- **Drivers and vehicles.** In-person document approval, suspension, and a CSV export of shift hours for manual payroll.
- **Sign-in.** Cognito via Amplify Gen 2 (invite-only staff pool, optional TOTP). There are seven roles, and regional staff only see their own region.

**Rider app demo (slice 2, early).** A phone-sized booking app at `book.abatransport.app` (or `/ride` on any host):

- Sign in with a phone number and a 6-digit SMS code. Outside production the code is also shown on screen, because SMS only goes to the log for now. A caregiver's number books for every rider they handle.
- Where → When → Needs → Review → Request. Then it shows "Finding the nearest van", the driver, van and plate, the ETA, the pickup code, and "has arrived".
- **Demo auto-dispatch** (Settings → Rider app demo; staging only, refused in production): rider requests are confirmed and given to the nearest suitable on-shift driver at once, "Now" rides are allowed, and the simulated van drives to the pickup and marks itself arrived. With it off, requests wait in the Dispatch queue like phone bookings.
- Sample numbers to sign in with: Ama Mensah `024 555 0142` (wheelchair), Adwoa Asante `026 555 0145` (caregiver, stretcher), Efua Boateng `027 555 0110` (walker).

**NHIS verification.** Riders show whether staff have checked their NHIS card (Riders → Mark verified). A rider awaiting verification becomes active when verified; changing the number clears the check.

Not built yet: the driver app, billing, reports, HR and payroll, WhatsApp, and the vehicle tracker adapters. SMS currently goes to a log provider until Aba chooses a Ghana SMS gateway (`backend/app/services/notify.py`).

## Run it locally

Requirements: Python 3.11+, Node 20+, PostgreSQL 15+.

```bash
# Database
createuser aba -P            # password: aba
createdb -O aba aba

# API
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
python -m app.seed           # SAMPLE Greater Accra data (invented people, placeholder rates)
ABA_SIMULATE_FLEET=true uvicorn app.main:app --reload --port 8000
pytest                       # needs a database called aba_test owned by aba

# Web app (new terminal)
cd web
npm install
npm run dev                  # http://localhost:5173 — pick a sample staff member to sign in
                             # http://localhost:5173/ride — the rider app
```

API docs are at http://localhost:8000/api/docs.

## Deploy (Pixel Media's AWS account first, then Aba's)

**Step-by-step commands: [docs/SETUP.md](docs/SETUP.md).** Amplify Hosting isn't offered in Cape Town, so the web app and staff sign-in run in London (eu-west-2) while the API and database, which hold rider data, stay in af-south-1.

The setup is the same in both accounts, so moving it to Aba's account means repeating these steps there.

**Rider data rule:** while this runs in Pixel Media's account, load **sample data only**. Real riders, with NHIS numbers, dates of birth and mobility needs, are loaded only once the app runs in Aba's own AWS account.

### API on EC2 (systemd)

1. Launch Ubuntu 24.04 (t3.small is plenty for the pilot) in `af-south-1`. Open ports 80/443 to the world and port 22 to your IP only. Add an SSH alias such as `aba-api`.
2. On the instance: `bash bootstrap-ec2.sh git@github.com:OWNER/aba-platform.git`. This:
   - creates the `aba` system user with `drwx------` on `/srv/aba`;
   - sets up the local Postgres, the venv, the deploy key, systemd and nginx.
3. Edit `/srv/aba/aba.env`: add the Cognito pool and client ids from `web/amplify_outputs.json`, the Google key, and CORS.
4. `sudo bash /srv/aba/app/deploy/deploy.sh`, then `sudo certbot --nginx -d api.abatransport.app`.
5. Load the staging sample data:
   ```bash
   sudo -u aba bash -c 'set -a; source /srv/aba/aba.env; cd /srv/aba/app/backend; /srv/aba/venv/bin/python -m app.seed'
   ```
6. Route 53: add an A record `api.abatransport.app` pointing at the instance's Elastic IP.

For every later deploy: `ssh aba-api 'sudo bash /srv/aba/app/deploy/deploy.sh'`. It runs git pull → alembic upgrade head → systemctl restart.

### Web app on Amplify Gen 2

1. Amplify → Create app → GitHub → this repo, branch `main`. Amplify detects `amplify.yml` with `appRoot: web`.
2. Environment variables: `VITE_AUTH_MODE=cognito`, `VITE_API_BASE=https://api.abatransport.app`, and a production map tile URL (`VITE_TILE_URL`). OpenStreetMap's public tiles are for development only.
3. Rewrites: add `</^[^.]+$|\.(?!(css|gif|ico|jpg|js|png|txt|svg|woff|woff2|ttf|map|json|webp)$)([^.]+$)/>` → `/index.html` (200) so page refreshes work.
4. Custom domain: `admin.abatransport.app`. Route 53 records are added automatically when the zone is in the same account.
5. Create staff:
   - in the API, run `python -m app.cli add-staff email "Name" role [--region GA]`;
   - in Amplify → Authentication → Users, create the same email.

   Staff get an invite email and set their password on first sign-in.

### Moving to Aba's account

Repeat both sections in Aba's account. Then `pg_dump` the staging database only if Aba wants to keep its test data; a production start would normally begin clean. Finally, point the `api` and `admin` DNS records at the new resources and retire the staging copy.

In Aba's account the database should move to RDS (Multi-AZ, encrypted). The API can stay on EC2 for the pilot, or move to ECS Fargate when volume needs it.

## Layout

```
backend/app/
  models.py              tables (money in pesewas, times in UTC)
  services/rides.py      ride lifecycle — the only place ride status changes
  services/booking_rules.py, fares.py, codes.py, settings.py, notify.py
  routers/               HTTP endpoints for staff
  seed.py, cli.py, simulator.py
backend/alembic/versions/0001_initial_schema.py
web/src/pages/           Dispatch, Book, Riders, Drivers, Settings
web/amplify/             Cognito user pool (Amplify Gen 2)
deploy/                  EC2 bootstrap, systemd unit, nginx, deploy script
```
