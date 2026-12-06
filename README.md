# JobPilot AI

## Overview

JobPilot AI is intended to help candidates manage the job-search process in one place: maintain a structured professional profile, manage a master CV and its versions, discover relevant jobs, understand matching results, prepare application documents, and track applications.


## Principles

1. Candidate control and approval of extracted professional information.
2. Explainable matching with a score breakdown.
3. Traceability from imported job postings to their original sources.
4. Private storage and owner-scoped access for candidate documents.
5. No mandatory paid AI dependency for core workflows.
6. Django modular monolith rather than premature microservices.
7. API-first development; frontend postponed.
8. Design, review, agree, then implement.

## Architecture

JobPilot is planned as a Django modular monolith. The initial release is one backend application with separated domain apps.

```mermaid
flowchart TB
    Client[Candidate / API Client] --> API[Django REST Framework API]
    subgraph App["Django Modular Monolith"]
        API --> Accounts[accounts]
        API --> Candidates[candidates]
        API --> Resumes[resumes]
        API --> Sources[job_sources]
        API --> Jobs[jobs]
        API --> Matching[matching]
        API --> Assistant[ai_assistant - optional]
        API --> Applications[applications]
        API --> Notifications[notifications]
    end
    App --> DB[(PostgreSQL)]
    Resumes --> Files[(Private File Storage)]
    Sources --> Providers[Public Job APIs / ATS Boards]
    API -. optional async work .-> Redis[(Redis)]
    Redis --> Worker[Celery Worker]
    Assistant -. optional .-> Ollama[Local Ollama]
```

### Django apps

| App | Responsibility |
|---|---|
| `accounts` | User identity, authentication, permissions |
| `candidates` | Candidate profile, skills, experience, education, certifications, preferences |
| `resumes` | Master CV, versions, extraction, review, generated documents |
| `job_sources` | Provider registry, company registry, ATS boards, adapters, sync metadata |
| `jobs` | Canonical job catalogue, source provenance, saved jobs |
| `matching` | Deterministic matching and explanations |
| `ai_assistant` | Optional AI analysis and writing |
| `applications` | Applications, status history, notes, interviews |
| `notifications` | In-app notification records and delivery |

See [`architecture.md`](docs/architecture.md) for detailed components, workflows, security boundaries, deployment, and open decisions.

## Technology direction

| Concern | Proposed technology | Purpose |
|---|---|---|
| Language | Python | Backend |
| Framework | Django | Application framework and ORM |
| API | Django REST Framework | REST API |
| Database | PostgreSQL | Relational source of truth |
| Background jobs | Celery + Redis (proposed) | Long-running/retryable tasks |
| HTTP | httpx | External integrations |
| HTML parsing | BeautifulSoup | Permitted HTML sources |
| PDF extraction | PyMuPDF | PDF text extraction |
| DOCX extraction | python-docx | DOCX text extraction |
| Payload validation | Pydantic where useful | Provider boundaries |
| Testing | pytest, pytest-django | Automated tests |
| Quality | Ruff | Linting and formatting |
| API docs | drf-spectacular | OpenAPI |
| Local environment | Docker Compose | Reproducible development |
| CI | GitHub Actions | Automated checks |
| Optional AI | Local Ollama | Optional AI without required paid API |

Versions and infrastructure must be confirmed when implementation begins. This is a proposed stack, not a claim that these dependencies are already configured.

## Core workflows

### Candidate onboarding
1. Candidate registers.
2. An empty `CandidateProfile` is created.
3. `JobPreference` is created when onboarding begins.
4. Candidate adds professional information and preferences.

### Resume upload and approval
1. Candidate uploads a PDF or DOCX.
2. JobPilot stores a new immutable resume version.
3. An extraction process identifies structured information.
4. Candidate reviews and corrects the extracted information.
5. Only approved reviewed data updates the candidate profile.
6. The new version becomes current.

A failed or rejected upload must not replace the previous current version. Manual profile entry remains possible.

### Job discovery and ingestion
1. Select active, eligible job sources.
2. Fetch through a provider-specific adapter using permitted access methods.
3. Validate and normalize the data.
4. Detect duplicates.
5. Create or update canonical postings.
6. Retain source identifiers, URLs, and observation metadata.

Potential sources include public job APIs and ATS platforms such as Greenhouse, Lever, and Ashby, subject to checking access methods, terms, rate limits, and attribution. Arbeitnow, Jobicy, and Remotive should be assessed individually. LinkedIn scraping is excluded.

Manual URL import, if included, must defend against SSRF: restrict protocols, block private/loopback/link-local/metadata addresses, re-check redirects, and enforce timeouts and response-size limits. Pasted text should remain an alternative.

### Matching
The initial matching engine compares candidate-approved profile data and preferences with eligible jobs. It returns a deterministic score and factor-level explanation. Weights and thresholds must be agreed and tested before implementation. Optional AI may summarize results but must not invent qualifications or unsupported evidence.

### Application preparation and tracking
Candidates may generate tailored CVs or cover letters, review them, and associate the exact documents used with an application. They can track statuses, notes, and interviews. Automatic submission is outside MVP scope.

## Data and privacy principles

- Each user owns one candidate profile.
- Candidate records are protected by owner-level authorization.
- UUIDs identify records but do not replace authorization.
- Resumes and generated documents are private.
- Uploaded files are validated for type, size, and content.
- Resume versions are immutable; promotion happens only after successful review.
- Extracted data is untrusted until candidate approval.
- Generated documents retain their source resume version and input snapshot.
- Imported jobs retain source provenance.
- Secrets and credentials must never be committed.

## Proposed repository structure

```text
jobpilot/
├── config/
│   ├── settings/
│   │   ├── base.py
│   │   ├── development.py
│   │   └── production.py
│   ├── urls.py
│   ├── asgi.py
│   └── celery.py
├── apps/
│   ├── accounts/
│   ├── candidates/
│   ├── resumes/
│   ├── job_sources/
│   ├── jobs/
│   ├── matching/
│   ├── ai_assistant/
│   ├── applications/
│   └── notifications/
├── shared/
│   ├── permissions/
│   ├── validators/
│   └── utils/
├── requirements/
├── docker/
├── tests/
├── docker-compose.yml
├── .env.example
├── manage.py
└── README.md
```

This structure is proposed and may evolve with the approved implementation.

## Local development

> The following is a proposed setup guide for when the repository foundation and referenced files have been created. It does not imply that the commands work against the current repository state today.

### Prerequisites

- Python compatible with the selected Django release
- Git
- Docker and Docker Compose (recommended)
- PostgreSQL if running the database outside Docker

### 1. Clone the repository

This creates a local working copy.

```bash
git clone https://github.com/mahmoudessam820/jobpilot.git
cd jobpilot
```

### 2. Create and activate a virtual environment

This isolates project dependencies.

```bash
python -m venv .venv

# Linux / macOS
source .venv/bin/activate

# Windows PowerShell
.venv\\Scripts\\Activate.ps1
```

### 3. Install dependencies

After the dependency manifest is committed, install the development requirements.

```bash
pip install -r requirements/development.txt
```

### 4. Configure environment variables

Copy the example file so local secrets and settings remain outside source control.

```bash
cp .env.example .env
```

On Windows, copy `.env.example` to `.env` using File Explorer or PowerShell. Set local values in `.env`; never commit real credentials.

### 5. Start supporting services

If the approved Docker Compose configuration is available, start its services.

```bash
docker compose up -d
```

PostgreSQL is expected. Redis is needed only if Celery is included.

### 6. Apply migrations

After Django models have been implemented, apply migrations to create/update the local database schema.

```bash
python manage.py migrate
```

### 7. Run the development server

Start Django's local server for API development and testing.

```bash
python manage.py runserver
```

API endpoints and the base URL will be documented after routes are designed and implemented.

## Testing and code quality

Intended checks:

```bash
pytest
ruff check .
ruff format --check .
```

Tests should cover domain rules, permissions, API behavior, provider adapters, database constraints, and critical workflows. Security tests should cover owner isolation, private file access, upload validation, and SSRF protections if URL import is included. Final commands depend on the committed project configuration.

## API documentation

The planned API will use OpenAPI documentation through `drf-spectacular`. Documentation should describe authentication, schemas, permissions, pagination, errors, and operation-status behavior. Endpoint paths and examples will be added after API design is approved and implemented.

## Development workflow

1. **Design:** define domain rules, constraints, API behavior, and acceptance criteria.
2. **Review:** inspect the proposal and discuss trade-offs.
3. **Agree:** confirm scope and decisions for the next deliverable.
4. **Implement:** make only approved changes.
5. **Test:** verify behavior and regression coverage.
6. **Document:** update docs to match the actual implementation.

Do not silently rename existing functions, change agreed schema decisions, or add infrastructure without review.

## Roadmap

1. Finalize architecture, database schema, and MVP decisions.
2. Establish repository, Django configuration, and development environment.
3. Implement accounts and candidate profile workflows.
4. Implement resume upload, extraction, review, and version management.
5. Implement job-source registry and provider adapters.
6. Build canonical job catalogue and source provenance.
7. Implement deterministic matching and explanations.
8. Implement saved jobs and application tracking.
9. Add document generation and optional AI assistance.
10. Add background processing and notifications if approved.
11. Harden security, tests, deployment, backups, and documentation.

## Contributing

Contribution guidelines, issue templates, and pull-request checks should be added when the repository contribution workflow is established.

Before contributing:
- Review the current project plan and architecture.
- Discuss substantial domain or schema changes before implementation.
- Keep changes focused and add tests for behavior changes.
- Do not add paid services or infrastructure without approval.
- Never commit secrets, private resumes, or candidate personal data.

## Security

Do not report security vulnerabilities in public issues. Configure a private reporting process before public launch. Until then, avoid sharing sensitive vulnerability details publicly and contact the repository maintainer privately.

## License

No license has been selected. Until a license is added, standard copyright restrictions apply; reuse and redistribution permissions have not been granted.

## Project documentation

- [`architecture.md`](docs/architecture.md) — system architecture, modules, workflows, security, deployment, and open decisions.
- `database-design.md` — database entities and relationships (add when finalized).

---

**Maintenance note:** This README describes design intent. Update status labels, setup instructions, endpoints, and roadmap as implementation becomes real. Do not mark planned capabilities as implemented until verified in the codebase.
