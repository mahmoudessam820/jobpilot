# JobPilot Provider Contract

- Adapters implement `ProviderAdapter` (`fetch_jobs`, `normalize`) and register
  via `register_adapter`; sync runners resolve them through `get_adapter`.
- Adapters are model-free and network-isolated: they return `FetchResult`
  (raw items + provenance hints) and never persist.
- Normalized records conform to `NormalizedJob` (pydantic, extra keys ignored);
  raw payloads are preserved separately for traceability.
- Frozen vocabularies: workplace_type {remote, hybrid, onsite, unknown};
  employment_type {full_time, part_time, contract, intern, unknown};
  seniority {intern, junior, mid, senior, lead, unknown}; currency ^[A-Z]{3}$.
- Error taxonomy: retryable = rate-limit/timeout/transport;
  permanent = config/terms/auth/payload. Retries consume this split.
- Default envelope: 10s timeout, 2MB max response, 30 req/min, concurrency 1,
  backoff 5s honoring Retry-After; per-provider overrides declared on adapters.
- Terms gate: no adapter may be enabled before its `terms_url` and
  `permitted_use_notes` are reviewed checklist.
