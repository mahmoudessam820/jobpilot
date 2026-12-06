# JobPilot AI — System Architecture

> **Status:** Architecture proposal for review  
> **Style:** Django modular monolith, API-first  
> **Implementation gate:** Open decisions below require confirmation before coding.

## 1. Goals and principles

JobPilot helps candidates discover relevant remote jobs, understand match quality, prepare application documents, and track applications.

- Keep the MVP free-first; core workflows must not depend on paid AI APIs.
- Use a Django modular monolith rather than premature microservices.
- Expose workflows through Django REST Framework; postpone the frontend.
- Use PostgreSQL as the relational source of truth.
- Preserve source traceability for imported jobs.
- Keep candidate-approved professional data under candidate control.
- Keep uploaded resume versions and generated documents auditable and immutable.
- Use deterministic, explainable matching first.
- Require human approval; do not auto-submit applications in the MVP.

## 2. High-level architecture

```mermaid
flowchart TB
    Client[Candidate / API Client] --> API[DRF API]
    Admin[Administrator] --> API
    subgraph Django["Django Modular Monolith"]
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
    Accounts --> DB[(PostgreSQL)]
    Candidates --> DB
    Resumes --> DB
    Sources --> DB
    Jobs --> DB
    Matching --> DB
    Applications --> DB
    Notifications --> DB
    Resumes --> Files[(Private File Storage)]
    API --> Redis[(Redis - proposed)]
    Redis --> Worker[Celery Worker - proposed]
    Worker --> DB
    Worker --> Providers[Public Job APIs / ATS Boards]
    Assistant -. optional .-> Ollama[Local Ollama]
```

This is a logical architecture, not a collection of microservices. The API and domain modules initially run in one Django project. A worker is a separate process only if asynchronous processing is enabled.

## 3. Django app responsibilities

| App | Responsibility | Main concepts |
|---|---|---|
| `accounts` | Identity, authentication, permissions | User |
| `candidates` | Candidate profile and preferences | CandidateProfile, Skill, CandidateSkill, CandidateExperience, CandidateEducation, CandidateCertification, JobPreference |
| `resumes` | Master CV, versions, extraction, review, generated documents | Resume, ResumeVersion, ResumeExtraction, ExtractionReview, GeneratedDocument |
| `job_sources` | Provider registry, company/ATS board registry, adapters, sync metadata | JobSource, Company, CompanyJobBoard |
| `jobs` | Canonical job catalogue and saved jobs | JobPosting, source provenance, SavedJob |
| `matching` | Deterministic scoring and explanations | Match result / score breakdown |
| `ai_assistant` | Optional AI analysis and writing | Provider interface, generation requests |
| `applications` | Application workspace and status history | Application, status history, notes/interviews |
| `notifications` | In-app notifications and delivery | Notification |

**Dependency rules**

- Views and serializers handle HTTP concerns; they should not contain complex business workflows.
- Domain apps own their models and business invariants.
- `matching` reads candidate and job data but does not own either.
- `ai_assistant` is optional and must not be required for core workflows.
- `job_sources` normalizes provider formats; `jobs` owns canonical postings.
- Avoid generic repository wrappers around Django ORM unless they protect a real boundary.

## 4. Request flow

```mermaid
sequenceDiagram
    participant C as Client
    participant V as DRF View
    participant D as Domain Operation
    participant DB as PostgreSQL
    C->>V: Request + credentials
    V->>V: Authenticate, validate, authorize
    V->>D: Validated input
    D->>DB: ORM read/write
    DB-->>D: Result
    D-->>V: Domain result
    V-->>C: Serialized response
```

- **Views:** HTTP orchestration, permissions, status codes.
- **Serializers:** request and response validation.
- **Domain operations:** multi-model workflows and business rules.
- **Models/constraints:** durable integrity and relational invariants.
- **Tasks:** long-running or retryable work when a queue is enabled.

Use database transactions for workflows that must succeed or fail together, especially resume approval and profile updates.

## 5. Background processing

Job-source synchronization, document extraction, and document generation may exceed normal HTTP request times.

```mermaid
sequenceDiagram
    participant C as Client
    participant API as Django API
    participant DB as PostgreSQL
    participant R as Redis
    participant W as Celery Worker
    C->>API: Start operation
    API->>DB: Create operation record
    API->>R: Enqueue task
    API-->>C: operation_id + pending
    R->>W: Deliver task
    W->>DB: Mark processing
    W->>W: Execute work
    W->>DB: Save result and final status
    C->>API: Poll operation status
    API->>DB: Read status
    API-->>C: Status and result reference
```

Reliability requirements:
- Make tasks idempotent where practical.
- Retry transient failures only; classify permanent failures.
- Persist operation status in PostgreSQL, not only in Redis.
- Apply timeouts, response limits, and bounded concurrency.
- Queue acceptance does not mean the business operation completed.


## 6. Job-source integration

Main concepts:
- `JobSource`: one provider/source definition.
- `Company`: shared company registry with origin and verification metadata.
- `CompanyJobBoard`: a company's ATS board configuration and identifier.
- **Adapter:** provider-specific fetch and parsing logic.
- **Normalized job:** validated internal representation.
- **Provenance:** source identifier, source URL, provider ID, and observation timestamps.

```mermaid
flowchart LR
    Trigger[Sync Trigger] --> Registry[Source and ATS Board Registry]
    Registry --> Adapter[Provider Adapter]
    Adapter --> Validate[Payload Validation]
    Validate --> Normalize[Normalization]
    Normalize --> Dedup[Duplicate Detection]
    Dedup --> Catalogue[Canonical Job Catalogue]
    Dedup --> Provenance[Source Provenance]
```

Ingestion rules:
1. Only active, verified source configurations are eligible for global synchronization.
2. Provider adapters isolate external response formats.
3. Validate payloads before persistence.
4. Normalize titles, locations, employment types, remote status, descriptions, and dates.
5. Preserve source identifiers and URLs.
6. Detect duplicates before creating/updating canonical postings.
7. Track first-seen and last-seen information and define stale/expired handling.
8. Respect provider terms, rate limits, attribution, and permitted access methods.

Potential providers include public job APIs and ATS platforms such as Greenhouse, Lever, and Ashby, subject to checking their current access methods and terms. Arbeitnow, Jobicy, and Remotive should be assessed individually. Manual URL or pasted-text import can be a fallback. Do not scrape LinkedIn.

Manual URL import must defend against SSRF: restrict protocols, block loopback/private/link-local/metadata addresses, re-check redirect destinations, impose timeouts and response-size limits, and reject unsafe content types. Pasted text should remain an alternative.

## 7. Core workflows

### Candidate onboarding
1. Candidate registers.
2. An empty `CandidateProfile` is created.
3. `JobPreference` is created when onboarding begins.
4. Candidate adds skills, experience, education, certifications, and preferences.
5. Candidate resources are owner-scoped.

### Resume upload and approval

```mermaid
flowchart TD
    Upload[Upload file] --> Version[Create immutable ResumeVersion]
    Version --> Extract[Extract structured data]
    Extract --> Review[Candidate reviews and edits]
    Review --> Approved{Approved?}
    Approved -->|Yes| Apply[Apply reviewed data transactionally]
    Apply --> Current[Promote version to current]
    Approved -->|No| Keep[Keep previous current version]
```

Invariants:
- Every upload creates a new immutable `ResumeVersion`.
- The previous current version remains active during processing.
- Extraction output is not authoritative candidate data.
- Only candidate-approved reviewed data updates the profile.
- Profile updates and current-version promotion occur in one transaction.
- Failed/rejected uploads do not replace the previous current version.
- Manual profile entry remains possible.

### Job ingestion
1. Select eligible source configurations.
2. Fetch through the provider adapter.
3. Validate and normalize.
4. Detect duplicates.
5. Create/update canonical postings and source provenance.
6. Record sync outcomes and timestamps.

### Matching
1. Load candidate-approved profile data and preferences.
2. Filter eligible active postings.
3. Calculate deterministic score and per-factor breakdown.
4. Return score, explanation, and missing/uncertain data.
5. Optional AI may summarize, but must not invent facts or replace deterministic evidence.

Weights and thresholds should be configurable and tested, not scattered through API views.

### Application preparation
1. Candidate saves a job.
2. Candidate optionally generates a tailored CV or cover letter.
3. Each generated document records its source resume version and input snapshot.
4. Candidate reviews the output.
5. Candidate creates an application and selects the exact documents used.
6. Candidate tracks status, notes, and interviews.
7. No automatic application submission in the MVP.

## 8. Data ownership and integrity

- `User` owns one `CandidateProfile`.
- Candidate profile owns candidate-specific experience, education, certifications, skills, and preferences.
- `Skill` is shared; `CandidateSkill` represents a candidate's association.
- `Resume` is the master CV container; `ResumeVersion` stores immutable uploads.
- `ResumeExtraction` records parser attempts; `ExtractionReview` stores candidate-reviewed data.
- `GeneratedDocument` records each output and its source inputs.
- `JobSource`, `Company`, and `CompanyJobBoard` describe ingestion configuration and verification.
- `JobPosting` is the canonical job record; provenance remains traceable.
- `Application` references the exact generated documents used.

Use database constraints for unique email, one profile per user, unique candidate-skill pairs, unique resume version numbers, and source identifiers. UUIDs do not replace authorization checks.

## 9. Security and trust boundaries

### Authentication and authorization
- Use a custom Django user model from the start.
- Email is the intended login identifier; enforce case-insensitive uniqueness.
- Use Django password hashing and established authentication mechanisms.
- Apply owner-scoped querysets and object-level permission checks to every candidate resource.
- Separate administrator permissions from candidate access.
- Select the API token/session strategy before implementation; do not invent custom cryptography.

### Files
- Store resumes and generated documents privately.
- Generate random server-side storage names.
- Validate extension, detected file type, size, and contents.
- Never expose private files through guessable public URLs.
- Check ownership on every download/preview.
- Treat extracted text and metadata as untrusted input.

### External content and AI
- Treat provider payloads, job descriptions, imported URLs, uploaded files, and model output as untrusted.
- Escape content in any future frontend.
- Never execute instructions found in job descriptions or uploaded documents.
- Validate AI output against expected schemas and candidate-provided facts.
- Never allow AI to invent experience, qualifications, employers, dates, or credentials.
- Keep secrets out of source control and non-secret provider configuration.

### Operations
- Use environment variables or a secret store.
- Configure allowed hosts, HTTPS, secure cookies, CSRF protections where applicable, and restrictive CORS.
- Apply throttling to sensitive/resource-intensive endpoints.
- Do not log passwords, tokens, or full private document contents.

## 10. Observability

- Structured logs with request/operation identifiers.
- Health/readiness endpoint for application and database.
- Task status and safe failure reasons.
- Provider sync metrics: attempts, successes, failures, records, duration.
- Resume processing metrics: attempts, failures, duration.
- Optional Sentry, subject to cost and data-handling review.

Use explicit operation states such as pending, processing, completed, and failed. Never return raw stack traces or provider credentials to API clients.

## 11. Technology stack

| Area | Proposal | Notes |
|---|---|---|
| Language | Python | Main backend language |
| Backend | Django 5.2 LTS | Confirm supported version at implementation |
| API | Django REST Framework | API-first |
| Database | PostgreSQL | Relational source of truth; JSONB for flexible preferences |
| ORM/migrations | Django ORM and migrations | One migration system for Django-owned tables |
| Background jobs | Celery + Redis | Proposed; MVP decision open |
| HTTP | httpx | Provider integrations |
| HTML parsing | BeautifulSoup, Crawl4AI | Permitted sources only |
| PDF extraction | PyMuPDF | Validate licensing/use requirements |
| DOCX extraction | python-docx | DOCX parsing |
| Payload validation | Pydantic where useful | Especially at provider boundaries |
| Testing | pytest, pytest-django | Unit, integration, API tests |
| Quality | Ruff | Linting and formatting |
| API docs | drf-spectacular | OpenAPI |
| Local environment | Docker Compose | Reproducible development |
| CI | GitHub Actions | Tests, lint, build checks |
| Optional AI | Local Ollama | Not a core dependency |

Keep the stack conservative; add dependencies only when they solve a concrete need.

## 12. Repository layout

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

Keep models, serializers, API views, URLs, tests, and domain operations close to their app. Do not turn `shared/` into a dumping ground.

## 13. Deployment topology

### Local development
- Django API process.
- PostgreSQL.
- Private media volume.
- Redis and Celery worker only if background processing is enabled.
- Optional local Ollama outside the core stack.

Use separate development and production settings. `.env.example` should contain variable names and safe example values, never real secrets.

### Initial production
- Django web process behind a reverse proxy or managed ingress.
- Managed or separately hosted PostgreSQL with backups.
- Private persistent file storage.
- Worker and Redis if Celery is enabled.
- HTTPS, environment-based secrets, health checks, and error monitoring.

Local Docker volumes are not a production backup strategy. Define database and file backup/restore procedures before storing valuable candidate documents.

## 14. Scaling strategy

1. Start with the modular monolith and measure bottlenecks.
2. Optimize database access, indexes, pagination, and N+1 queries.
3. Move slow/retryable work to workers when needed.
4. Control provider load with rate limits, bounded concurrency, timeouts, and retries.
5. Move to private object storage when deployment or scale requires it.
6. Add caching only with clear invalidation rules.
7. Split services only when independent scaling, deployment, or ownership justifies it.

## 15. Decisions requiring review

| Decision | Current proposal | Status |
|---|---|---|
| Architecture | Django modular monolith | Agreed direction |
| API | Django REST Framework | Agreed direction |
| Database | PostgreSQL | Agreed direction |
| Frontend | Postponed; API first | Agreed direction |
| AI | Free-first; optional local Ollama | Agreed direction |
| Matching | Deterministic and explainable first | Agreed direction |
| Applications | Human-controlled; no auto-submit | Agreed direction |
| Celery + Redis | Proposed for long-running tasks | Confirm MVP inclusion |
| Notifications | Dedicated app proposed | Confirm MVP scope/delivery |
| Authentication | Established Django-compatible mechanism | Select exact session/token approach |
| Providers | Public APIs and selected ATS platforms | Verify terms/access per provider |
| Manual URL import | Proposed with SSRF protections | Confirm MVP inclusion |
| Hosting/storage | Private persistent storage | Select provider and backup plan |
| Matching weights | Configurable deterministic scoring | Define factors and thresholds |

## 16. Architecture acceptance checklist

- [ ] Django app boundaries and data ownership are clear.
- [ ] Database design matches the approved ERD.
- [ ] Resume versions are immutable and approval controls promotion.
- [ ] Imported jobs retain source provenance.
- [ ] Provider adapters isolate external formats.
- [ ] Candidate resources enforce owner-level authorization.
- [ ] File storage is private and uploads are validated.
- [ ] URL import, if included, has SSRF protections.
- [ ] Matching is explainable and does not require paid AI.
- [ ] Generated documents retain source version and input snapshot.
- [ ] Application submission remains candidate-controlled.
- [ ] MVP scope for workers, notifications, and providers is agreed.
- [ ] Backup, restore, logging, and deployment are documented.

**Next review gate:** compare this architecture with the approved database design and resolve open decisions before implementation. Do not silently change the schema or add infrastructure during coding.
