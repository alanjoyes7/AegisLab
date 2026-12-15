# Work on AegisLab before dedicated hardware arrives

The software-first release adds a persistent local evidence API and an offline acceptance workflow. It does **not** require an STM32, Raspberry Pi, network tap, GPU, external scanner target, or paid API.

## What is ready

- Existing React workspace, with all upstream demo, account-link, and export changes preserved.
- Single-operator API token protection for all data endpoints. Without a configured token of at least 24 characters, those endpoints fail closed. Health and API documentation remain accessible locally.
- Persistent projects, asset inventory and local scope previews.
- Real ZAP Traditional JSON imports, validation, redaction, deduplication, immutable assessment snapshots and hashes.
- Finding priority derived from current asset criticality; remediation notes and rationale validation.
- Synthetic vulnerable/patched fixtures in projects separated from real scanner evidence.
- Chronological assessment comparisons and downloadable JSON reports.
- Local audit records and schema migrations for SQLite and PostgreSQL.
- Tests that work without dedicated hardware, a real target, Redis, or Docker.

The hosted React app still uses browser storage. The API is a separately runnable local workflow accessed through its OpenAPI interface or an API client. The optional portfolio/Firebase account page does not authenticate this API and does not sync browser records to the database.

## Option A: lightweight SQLite setup

Use Python 3.13 (the CI target); the current suite also passed locally on Python 3.12. A normal development laptop is sufficient for the evidence API. Node 22.12+ is needed only if you also run the frontend.

From the repository root on Ubuntu/macOS:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r apps/api/requirements.txt
python scripts/setup_local.py --mode sqlite
python scripts/offline_workflow.py
python scripts/local_api.py
```

On Windows, create the environment with `py -3.13 -m venv .venv`, then activate it with `.venv\Scripts\Activate.ps1` in PowerShell; run the remaining `python` commands as above. WSL2 can use the Ubuntu commands.

`setup_local.py` creates a random API token in a git-ignored `.env` without printing it and refuses to replace an existing configuration. `local_api.py` applies migrations and listens only at `127.0.0.1:8090`. SQLite data is stored in the git-ignored `.local/aegislab.db` directory. Redis is explicitly not required in this mode; `/health` reports `not_required` rather than pretending Redis is running.

Open http://127.0.0.1:8090/docs and choose **Authorize**. Use the `API_TOKEN` value from your own local `.env` as `X-AegisLab-Token`. Keep that value private; never paste it into a public issue or commit it. The OpenAPI client is enough to use the complete persistent evidence workflow below.

If `.env` already exists, keep it and add a freshly generated `API_TOKEN` of at least 24 characters. To use SQLite, set `DATABASE_URL` to an absolute SQLite URL, create its parent directory, and set `REDIS_REQUIRED=false`. Do not change a working database URL without backing up the database first.

## Persistent workflow through /docs

1. `POST /api/v1/projects`: create a project and retain its UUID.
2. `POST /api/v1/projects/{id}/assets`: register a URL and criticality. Explicit local approval is optional. Public URLs may be recorded but cannot be approved for active scanning.
3. `POST /api/v1/projects/{id}/scans/preview`: check stored origin, port, path and exclusions. The result explicitly says that no traffic was sent and DNS/redirects were not tested.
4. `POST /api/v1/projects/{id}/assessments/import`: send the complete ZAP Traditional JSON report as the JSON request body, maximum 5 MB. Do not wrap it in an additional `report` field. No upload is sent to the target website.
5. `GET /api/v1/projects/{id}/findings`: inspect normalized findings, evidence, priorities and provenance.
6. `POST /api/v1/findings/{id}/remediations`: record owner, status and rationale. `confirmed`, `accepted_risk`, and `false_positive` require a note; manual `fixed` and `regressed` transitions are rejected.
7. Import a later report, then `POST /api/v1/projects/{id}/comparisons` with its `current_id` and the earlier `previous_id`.
8. `GET /api/v1/projects/{id}/report`: download the evidence report. Assessment history and audit routes are available separately.

For a demonstration with no real target, use `POST /api/v1/projects/{id}/assessments/fixture` with `{"state":"vulnerable"}`, followed later by `{"state":"patched"}`. These are explicitly synthetic fixtures, not scanner executions. A project cannot mix them with real evidence imports.

## Interpreting comparisons

Comparisons return `still_present`, `new_observations`, and `not_observed`, along with source/version and site consistency flags. A missing ZAP alert may mean the page was not visited or the check did not run. Consequently the verification outcome stays **inconclusive**, even for the patched fixture, and no finding is automatically closed. This prevents false claims while retaining useful before/after evidence.

The original raw report stays with the operator. AegisLab retains a normalized, redacted snapshot; its SHA-256 covers that snapshot, not the original report. Pattern redaction is best effort: inspect evidence before sharing. Local audit records are append-only through these API routes but are not tamper-proof against a database administrator.

## Option B: PostgreSQL and Redis using Docker

For a fresh checkout with no `.env`:

```sh
python scripts/setup_local.py --mode docker
docker compose up -d --build
```

The API container runs migrations automatically. Services publish only on loopback. The database password and API token are generated locally. Reserve enough disk space for Docker images and volumes; a machine running just the SQLite API does not need these containers.

To use the frontend separately:

```sh
npm ci
npm run dev
```

Vite forwards `/api` health requests to the local API. Browser workspace records are not automatically synchronized to it.

## Verification commands

```sh
# Run from the root, with the Python environment activated.
python scripts/offline_workflow.py
cd apps/api
python -m pytest -q
ruff check app tests alembic
mypy app --ignore-missing-imports
cd ../..
npm test
npm run build
npm run format:check
```

GitHub Actions also migrates a real PostgreSQL database and checks Redis and API persistence. The offline acceptance test uses a temporary database and removes it afterward; it cannot erase your configured workspace.

## What is not complete

This milestone is not the full seven-phase platform. Remaining work includes connecting the React workspace to the persistent API, multi-user identity and permissions, an isolated live ZAP worker and job lifecycle, independent DNS/redirect enforcement, coverage-backed fix verification, Nmap/PCAP/dependency adapters, and measured research experiments. No live scanner was enabled or external target tested here. These gaps are software/review tasks; buying hardware alone does not complete them.
