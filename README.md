# Eidact: the operational layer, with Pitot and Crew on top

Eidact as a hosted service: a client's team signs in at one link, uploads
their Excel files, and works in three separate apps: **Pitot** (stock and
ordering) at `/`, **Crew** (store staffing) at `/crew` and **Compass** (range
and shelf space) at `/compass`. The sign-in page has a tab for each. They run
on one server and share the same accounts, limits and activity log. Several clients can share one server; each sees only their own
data.

- **Put it online for free:** [docs/deploy.md](docs/deploy.md) (Oracle Cloud
  free server + Cloudflare Tunnel at `app.eidact.com`, about an hour).
- **Run it on your laptop:** below.

The files in `demo/inbox/` are synthetic: 20 stores, 40 FMCG products,
6 suppliers and 91 days of history, with problems planted on purpose so the
data checks have something to find. For Crew there are also 8 weeks of
hourly bill counts, 162 staff and a leave list (`python3 tools/make_crew_demo.py`
remakes them). For Compass: a 144-product catalogue with need-states, each
store's range and facings, shelf space per category, 26 weeks of weekly sales
and three past range changes (`python3 tools/make_compass_demo.py`).


## Run it on your laptop

You need Python 3.12 and a Postgres database. The easy way to get Postgres is
Docker Desktop; any Postgres 14+ works.

```powershell
cd C:\dev\eidact-saas
docker run -d --name eidact-db -p 5432:5432 -e POSTGRES_USER=eidact -e POSTGRES_PASSWORD=eidact -e POSTGRES_DB=eidact postgres:16-alpine

py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt

# two terminals:
.\.venv\Scripts\python.exe -m eidact.worker
.\.venv\Scripts\python.exe -m uvicorn eidact.api:app --port 8000
```

Open http://localhost:8000. On a laptop the app creates a **demo client** by
itself, queues its first build, and shows the demo accounts on the sign-in
page. Every demo password is `demo-pass-1234`.

| Email | Role | Can |
|---|---|---|
| `rhea@demo.eidact.com`, `arjun@…` | Planner | Approve up to ₹5L, send bigger plays up, answer Pitot's questions |
| `vikram@demo.eidact.com` | Head of supply | Approve up to ₹25L, upload files, see the team and rules |
| `pooja@demo.eidact.com`, `imran@…` | Store manager | Their own store only: shelf checks, deliveries, transfers |
| `meera@demo.eidact.com` | Viewer | See everything, change nothing |
| `admin@demo.eidact.com` | Admin | Add and remove people, upload files, run builds |

**Tests:** create an empty database the tests may wipe, then run them:

```powershell
docker exec eidact-db createdb -U eidact eidact_test
$env:EIDACT_TEST_DATABASE_URL="postgresql://eidact:eidact@localhost:5432/eidact_test"
.\.venv\Scripts\python.exe -m pytest -q
```

They cover the approval rules, the order maths, the approve-and-escalate flow,
decisions surviving a rebuild, clients never seeing each other's data, first
password change, upload checks, sign-in limits and the production defaults.


## Work on it in VS Code (Mac)

Open this folder in VS Code (File › Open Folder). Everything runs from
**Terminal › Run Task…**:

| Task | What it does |
|---|---|
| Pitot: fresh start (deletes the database) | New database, new Python setup, fresh demo. Asks first. |
| Pitot: start (⌘⇧B) | Runs the app and the worker side by side, and opens http://localhost:8000 |
| Pitot: share a link | A public https link while your Mac stays awake |
| Pitot: stop | Stops the app, the worker and the link |
| Pitot: rebuild the demo data | Queues a demo build |
| Pitot: run the tests | All the automatic checks, on a separate test database |
| Pitot: make the Mac app | Pitot.app and Pitot.dmg in `desktop/dist` |

With the Python extension installed, the Run and Debug panel has "Pitot app (debug)"
for stepping through the code.

## Make it a Mac app to share

`./desktop/build_mac.sh` turns Pitot into `Pitot.app` and `Pitot.dmg`. They're a
double-click app with the database built in, so it needs no setup on the other
person's Mac. See [desktop/README.md](desktop/README.md) for what the people you send it to do.

## The screens

Built to the finalized Pitot designs, in the Eidact look (Inter, navy, amber).
Each role sees its own set.

| Screen | Who | What it shows |
|---|---|---|
| Sign in | everyone | Email and password; new people choose their own password first |
| Today | planners | The day's plays, biggest first, with the network, routine orders and waiting items alongside. Filter by department, category, product, region or store; the numbers and the queue follow the filter |
| Approvals | head of supply | Plays sent up with the planner's note, plus big plays not sent up yet; approve, approve less, send back |
| A play in full | planners, managers | Why, a shelf chart with and without it, options compared, every line with tick boxes to approve part of it |
| Network | analysts | Every store coloured by stock against need, by region and cluster, with the fixes Pitot suggests. The category chips change the four headline numbers only |
| Products | analysts | Every product, with Pitot's spike questions answered on the product page |
| Orders | analysts | Orders by supplier: waiting, needs a manager, ready, on the way; supplier minimum, record and monthly budget |
| Results | analysts | What was decided, shelves stocked over 12 weeks, forecast accuracy by category |
| What-if | analysts | Change shelf targets, supplier delivery times or demand and see the effect on shelves, lost sales and stock. Or pick one product, at one store, a region or all stores: see its baseline, trend and weekly pattern, change any assumption and see the forecast, order and shelf move |
| Ordering rules | analysts | Shelf targets, category settings, auto-order rules, limits (read-only for now) |
| Forecast review | analysts | Weekly miss against a simple average, by category, and the biggest misses with a likely reason |
| Suppliers | analysts | On time, in full, promised against real delivery time, with each supplier's delivery spread |
| Promotions | analysts | Offers on a 6-week timeline, the order each one needs and when to place it |
| Data health | analysts | A data score, every file, every problem and what Pitot did about it, rows held aside |
| Eido | analysts | Questions answered from the semantic layer, with the numbers, files and query behind each answer |
| Store page | store managers | A phone-sized list: shelf checks, deliveries, sends, and "a customer asked for something we didn't have" |
| Team and access, Files and builds, Activity log | admins, managers | People, uploads and builds, and every action logged |

### Crew

| Screen | Who | What it shows |
|---|---|---|
| Today | planners, managers | Next week's roster decisions: pharmacist gaps, short hours to fill, shifts to trim, leave to answer. Approve inside your limit, send bigger ones up with a note. Filter by region, store and day |
| Coverage | planners, managers | Every store × day × morning, afternoon and evening, short or over against what its customers need; draft, approved or with every suggestion |
| Rosters | planners, managers | One store's week: hour-by-hour need against people, who's on when, every person's hours against contract, the rules kept, its changes and leave |
| A decision | planners, managers | The options side by side (people the store has, a nearby store, agency) with the hour-by-hour effect of each |
| People | planners, managers | Everyone's hours, skills, overtime and weekends, flagged people first |
| What-if | analysts | Change customers served per person, customer numbers or part-timers; Crew drafts the roster again and compares |
| Staffing rules | analysts | The rules every roster keeps (read-only for now) |
| Store page | store managers | "Your team next week": cover by day, changes and leave |

### Compass

| Screen | Who | What it shows |
|---|---|---|
| Range reviews | category managers, managers | Range plans, one per category and store group: what to drop, add and give more room, the margin a year, and the sales at stake. Approve inside your limit, send bigger ones up |
| A plan | category managers, managers | Every change with the stores it's at and why; tick the ones you agree with, or leave one store out; each store's shelf before and after, one block per facing |
| Range map | category managers | Every line by margin per facing and how many shoppers would be lost if it went; where it's carried and how it sells in each store group |
| Stores | category managers | One store: each category's space used, slow lines, gaps (lines that sell in stores like it), its shelf and its changes |
| Store groups | everyone in the team | Stores grouped by what their shoppers buy, and what each group buys more and less of |
| Did it work? | category managers, managers | Past range changes measured against stores like them that didn't change |
| Range builder | analysts | Switch lines on and off and change facings for one store and category; margin, sales and shelf fill as you go |
| Range rules | analysts | The rules every plan keeps (read-only for now) |
| Store page | store managers | Approved shelf changes for their store, ticked off as they're done |

Eido answers a fixed set of questions from live data in this version; typed
questions are matched to the closest one. Plain-English questions need the
language model, which isn't connected yet.

## How it's built

```
 browser ──HTTPS──▶ Cloudflare ──tunnel──▶ app (FastAPI, 2 processes) ──▶ Postgres
                                              │ reads                      ▲ plays, decisions,
                                              ▼                            │ people, audit, jobs
                                  analytics.duckdb per client ◀── worker ──┘
                                              ▲ writes a new copy, swaps it in
                                   uploaded Excel files per client
```

| Piece | Where | What it does |
|---|---|---|
| Settings | `eidact/settings.py` | Everything that changes between laptop and server, from environment variables |
| People and sign-in | `eidact/auth.py`, `migrations/` | Accounts in Postgres, hashed passwords and session tokens, sign-in limits, temporary passwords |
| Clients | `eidact/tenants.py`, `eidact/admin.py` | Each client has its own settings (limits, roles, planning), people and files |
| Load and check | `eidact/ingest.py`, `contracts/files.yml` | Checks every Excel file; bad rows are held aside with their Excel row number |
| Clean, match, core model | `sql/` | One table per business object and the store × product × day grid with the stockout correction |
| Semantic layer | `semantic/metrics.yml`, `eidact/semantic.py` | Every business number defined once, with each user's data scope applied |
| Pitot | `eidact/pitot.py` | Positions, buffer stock, sales at risk, then plays and store tasks |
| Saving plays | `eidact/plays.py` | Writes plays to Postgres with stable ids, so rebuilds never undo a decision |
| Approvals | `eidact/workflow.py` | Who can do what, limits, escalation, the audit log; each play locked while decided |
| Builds | `eidact/build.py`, `eidact/jobs.py`, `eidact/worker.py` | A queue in Postgres; the worker runs builds, nightly and on request |
| Crew | `eidact/crew.py` | Staff needed each hour from bills, the draft roster within every rule, and the decisions for what it can't cover |
| Crew decisions | `eidact/crewflow.py`, `eidact/crewapi.py`, `migrations/003_crew.sql` | Stored like plays with stable keys, the same limits, escalation and audit log; the API for the Crew screens |
| Compass | `eidact/compass.py` | Sales rates, store groups, demand transfer, gaps, shelf fit, the optimiser, range plans and measuring past changes |
| Compass plans | `eidact/compassflow.py`, `eidact/compassapi.py`, `migrations/004_compass.sql` | Plans with part approval, limits on sales at stake, escalation and audit; the API for the Compass screens |
| App | `eidact/api.py`, `web/` | The API and the screens (`web/js/crew.js` for Crew, `web/js/compass.js` for Compass) |

**Two stores, on purpose.** Postgres holds everything people decide: accounts,
plays, approvals, tasks, the audit log. DuckDB holds the numbers, rebuilt from
the files: one file per client, read-only to the app. A build works on a copy
and swaps it in when every step has passed, so the app never shows half-built
numbers, and a file that didn't arrive keeps its last good table.

**Rebuilds keep decisions.** Each play has a key (date, kind, what it's
about). A rebuild of the same day refreshes open plays under the same id and
leaves decided ones exactly as decided. A newer day's data marks yesterday's
undecided plays as replaced. This was the top gap in the MVP.

**Client separation.** Every row carries the client's id, and every query
filters on the client of the person signed in, which comes only from their
session. A test signs in as another client and checks it can see, approve
and list nothing of the demo client's.


## The approval rules

Per client, starting from `config/settings.yml`, enforced in one place
(`eidact/workflow.py`) for the screens, the API and the tests.

- A play over your limit can't be approved by you. Send it to someone with a higher limit.
- Whoever sends a play up can't also approve it.
- Rejecting needs a reason; sending up needs a note.
- Store managers see and act on their own store only, in the screens and in every query.
- Viewers and admins can't decide plays.
- Routine reorders go out on their own only if every line is under ₹50,000,
  the supplier was on time at least 80% of the time, the store won't run out
  before delivery, and its stock file arrived.
- Every action, and every refused attempt, is logged with who, when and from where.

Approved actions download as a CSV for the client's ERP team. Nothing is
written into the ERP directly.


## Known limits

- **Compass's demand transfer is a rule of thumb** (similar need-state, brand,
  pack size, price tier), not yet fitted from the client's own past switches;
  Did it work? is where it gets checked. It plans ranges and facings, not
  where on the shelf a line goes.

- **Crew drafts next week only**, from the last 4 weeks of bills, with
  customers per person as the one service rule. It doesn't yet send shifts
  to staff or export to payroll; approved changes show on the store page.

- **The forecast is a simple weighted average** (`pitot.forecast()`). The
  LightGBM model from the Pitot repo replaces that one function.
- **No password-reset email or single sign-on yet.** Admins reset passwords in the app.
- **Rules are changed by Eidact, not in the app yet.** They're stored per client in Postgres.
- **Eido isn't wired in.** It should call `POST /api/query` with names from
  `semantic/metrics.yml`, never raw SQL, as the Explore screen does.
- **One server.** See the end of docs/deploy.md for what that means for a client.
