# JobPilot AI

API-first, Django modular-monolith backend that helps candidates discover remote jobs, understand deterministic match scores, prepare tailored application documents, and track applications.

> Status: Phase 1 (foundation). No domain models implemented yet.

## Documentation
| Artifact | Path | Status |
| --- | --- | --- |
| Phases & daily build plan | `docs/JobPilot_Project_Phases_and_Daily_Build_Plan.md` | Revision 2 |
| Frozen schema design | `docs/job-pilot-v3.sql` | Frozen at Phase 0 gate |

## Local setup
Documented from Day 6 onward (Docker Compose + `.env.example`).

## Branch strategy
- `main` stays releasable.
- Branches: `feature/<scope>`, `fix/<scope>`, `chore/<scope>`, `docs/<scope>`.