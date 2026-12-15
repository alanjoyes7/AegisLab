# AegisLab

A local-first security evidence and remediation workspace for authorized environments.

[Open the public evidence demo](https://alanjoyes-aegislab.onrender.com/)

## Try the evidence workflow

Open **Juice Shop Lab** to review a synthetic finding. Inspect its priority factors, assign an owner, record a remediation decision, and export the findings or a prioritized open-remediation queue for review. To work with your own evidence, create a project and import an OWASP ZAP JSON report.

The React workspace stores projects in this browser. It normalizes imported findings, redacts common sensitive patterns, deduplicates by evidence key, and records an audit trail. A separate local FastAPI service demonstrates project CRUD and dependency health. Scanning and automatic fix verification are disabled.

[Existing ChatGPT Site for authorized viewers](https://aegislab-security-workspace.meshedlynx128.chatgpt.site)

## Review one of your deployed projects

Create a project in the evidence workspace, then use **Assets & scope → Add an asset** to enter the exact HTTPS origin you're authorized to assess. Leave the local-lab approval box unchecked for a public site. Public origins are evidence-only and scope preview blocks them. Import authorized evidence as a ZAP JSON report through **New assessment → Import a ZAP report**, then review and prioritize the imported findings. The public workspace does not send scan traffic to the URLs you register.

## Run the web app

Requirements: Node.js 22.12+ and npm.

```sh
npm ci
npm run dev
```

Open the Vite URL printed in the terminal. Use **Settings → Export full backup** to preserve your browser data; **Restore a backup** validates and restores it after explicit replacement confirmation. Browser data does not sync between devices, origins, or user accounts. Clearing site data removes it.

```sh
npm test
npm run build
npm run format:check
```

The production static build is `dist/`. The tracked `.openai/hosting.json` associates this checkout with its deployed Site. Forks must remove that project identity before registering their own Site.

## Run the local API foundation

Requirements: Docker Engine with Compose v2. Ports 5432, 6379, and 8090 must be available locally.

```sh
python scripts/setup_local.py --mode docker
docker compose up -d --build
curl http://127.0.0.1:8090/health
```

For an existing `.env`, preserve it and configure a random `API_TOKEN` of at least 24 characters. Data routes require it in `X-AegisLab-Token`; otherwise they fail closed. The API container applies Alembic migrations before starting. Expected health response: `status: healthy`, PostgreSQL and Redis `healthy`, scanner `disabled`. OpenAPI: <http://127.0.0.1:8090/docs>. Start Vite separately and use **Settings → Check local API** to inspect real dependency health through `/api/v1/health`.

```sh
docker compose exec api python -m pytest -q
docker compose exec api ruff check --no-cache app tests alembic
docker compose exec api mypy app --ignore-missing-imports --cache-dir=/tmp/aegislab-mypy
docker compose down
```

`docker compose down` preserves database volumes. Do not expose this single-operator development API, Redis, or PostgreSQL publicly. The example database password is only for an isolated local development environment.

## Workflow

1. Explore **Juice Shop Lab**, which contains only synthetic fixtures.
2. Create your own project. Register assets and review criticality and scope.
3. Use **New assessment → Import a ZAP report** to process a JSON export up to 5 MB. Imported assets are unapproved by default; an import never sends traffic to its targets.
4. Review severity, confidence, evidence, and contextual priority. Confidence is the normalized ZAP confidence code, not an exploitation probability.
5. Record owner, remediation status, and rationale. “Fixed” is unavailable without a verified comparison engine.
6. Export JSON for full evidence context, CSV for triage, or print to PDF for a review summary.

Reports remain in the browser. Common credential, session, token, and email patterns are redacted, but review every export for sensitive details. Original raw scanner files remain your responsibility; AegisLab retains a redacted normalized snapshot and hashes that snapshot.

## Priority and relationships

Formula v1: `min(100, round(severity baseline + 3 × asset criticality + 5 × confidence))`.

Severity baselines: critical 85, high 65, medium 40, low 15, informational 0. Asset criticality is 1–5; confidence is 0–1. This is **not CVSS**. No CVSS scores are fabricated. The UI shows every factor.

Graph edges infer a shared canonical asset origin. They establish context, not an exploitable attack chain. Click a link for its rule, source, and confidence. The data table exposes the same relationships.

## Layout

- `apps/web/src`: interface, domain logic, fixtures, unit and component tests.
- `apps/api`: local FastAPI app, SQLAlchemy models, Alembic migration, API tests.
- `infrastructure/docker`: restricted API container definition.
- `docker-compose.yml`: PostgreSQL, Redis, and local API.
- `docs/decisions/001-release-boundary.md`: architecture, scope, and security boundaries.
- `docs/STATUS.md`: verified checks and outstanding limitations.
- `.github/workflows/ci.yml`: frontend and API validation.

See the release boundary document before extending scanner functionality. This is an evidence-workspace release, not the entire seven-phase research platform and not a production-hardened scanning service.

The hosted demo links to optional accounts. See the [portfolio account setup](https://github.com/alanjoyes7/alanjoyes7#optional-portfolio-accounts) to activate email/password authentication with Firebase Spark. The public demo remains available and does not share or sync its sample data with the account page.
