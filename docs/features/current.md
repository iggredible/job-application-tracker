# Current Feature: 18.1 pgvector Setup

## Status

<!-- Not started | Planned | In progress | Completed -->

Not started

## Goals

<!-- What the spec requires, as bullets. -->

Make pgvector and the Voyage client available, with no feature code yet.

- `backend/pyproject.toml`: add runtime dependencies `pgvector` and `voyageai` (approved)
- New migration `backend/alembic/versions/0011_enable_pgvector.py` (`down_revision` `0010`): `CREATE EXTENSION IF NOT EXISTS vector`. The downgrade drops it
- `.github/workflows/ci.yml`: change the Postgres service image from `postgres:16` to `pgvector/pgvector:pg16`
- `app/core/config.py` `Settings`: add `voyage_api_key: SecretStr = SecretStr("")` and `embedding_model: str = ""`. Add both to `.env.example`
- README Prerequisites: pgvector for PostgreSQL 16 (for example `brew install pgvector`)
- `docs/project-overview.md`: add `pgvector` and `voyageai` to the Approved Packages table, and make the Out of Scope list agree with the evidence store (uploads of `.md` and `.txt` documents, and vector search, are now in)
- `tests/test_architecture.py`: add a test like `test_only_the_ai_package_imports_the_anthropic_sdk`, for `voyageai`
- A test asserts the `vector` extension exists in the test database
- Do not create tables, call Voyage, or touch services

## Decisions

<!-- Choices made while planning or building, with the reason. -->

## Notes

<!-- Constraints, references and anything the next session needs. -->

- Spec: `docs/features/18-evidence-store/18.1-pgvector-setup-spec.md`. Feature 18 is built as ten specs (18.1 to 18.10) in order; overview in `docs/features/18-evidence-store/README.md` (shared decisions 1 and 3 apply here).
- References: `docs/project-overview.md` (AI Design: Retrieval; Approved Packages; Out of Scope), pgvector (https://github.com/pgvector/pgvector), pgvector-python (https://github.com/pgvector/pgvector-python).
- Done when: `make setup` runs the migration on the dev and test databases, the extension test passes, and `make test` and `make lint` pass. Update `docs/features/current.md`.
- Creating an extension needs a database role that is allowed to. Say so in the error `make setup` prints if the extension is not installed on the server, and do not widen the role's rights from the Makefile.
- Registering the vector type on psycopg 3 connections (`pgvector.psycopg.register_vector`) is only needed once a query sends or reads vectors. If 18.3's tests need it, add the connection hook there. It must tolerate a database that has not been migrated yet, because `register_vector` raises if the type is missing.
- The `vector` type's HNSW index supports up to 2,000 dimensions. Keep that in mind when 18.3 picks `EMBEDDING_DIMENSIONS`.
- State at load: Alembic head is `0010`. The `docs/project-overview.md` edits (Approved Packages row and Out of Scope wording) were already made in commit `dc20bb6`; verify them when planning and do not redo them.
- `.env.example` lives at the repo root (there is no `backend/.env.example`).

## History

- Doc review before feature 1: resolved contradictions between CLAUDE.md, the overview, the architecture and the specs, and fixed design gaps (snapshot, guardrail holes, metrics rules).
- 01 Project scaffold (2026-11-18): FastAPI health check with request logging, Alembic baseline, React app shell, Makefile, Procfile and CI; all checks green.
- 02 Applications CRUD (2026-11-18): create, list, view and edit applications through a shared dialog, with a service and repository behind four endpoints; stage is not editable here.
- 03 Stages and Timeline (2026-11-18): enforced stage transitions and guards as data, `change_stage()` as the only stage writer, an append-only timeline with notes, and stage counts, filter, last activity and stale tags on the list.
- 04 Base Resume (2026-11-18): one editable Markdown base resume, kept to a single row by a unique partial index, behind `GET` and `PUT /resume` and an editor page with a "How this is used" panel.
- 05 AI Foundation (2026-11-19): one AI client wrapper with structured outputs and a database call log (`ai_calls`, append-only, written in its own transaction), typed errors, a price table, an in-memory sink and a test fake; no UI.
- 06 Posting Analysis (2026-11-19): one AI call turns a posting into a draft analysis (requirements and keywords) that the user approves or rejects, behind four endpoints, a lock per application and a card on the detail page.
- 07 Keyword Coverage (2026-11-19): a pure `keyword_coverage()` function and `GET /applications/{id}/coverage` that measure the base resume against the posting keywords, shown as a percentage, progress bar and Covered and Missing badges on the Posting analysis card.
- 08 Tailored Resume Draft (2026-11-19): one AI call writes a structured draft from the base resume and the approved keywords, rendered to Markdown by code and saved as a `draft` behind `POST` and `GET /applications/{id}/tailored-resumes`, with two guards, a lock per application, a `draft_markdown` trigger and a Locked, Ready and Draft section on the detail page.
- 09 Guardrail Check (2026-11-19): a pure `check()` flags employers, titles, dates, numbers, skills and keywords that the base resume lacks and stores them as generated in `resumes.guardrail_flags`, and a pure `current_flags()` recalculates what the user sees, shown as a warning box above the draft.
- 10 Tailored Resume Review (2026-11-19): the user edits a draft beside the base resume, then approves or rejects it behind `PATCH /resumes/{id}` and `POST /resumes/{id}/approve` and `/reject`, with outcome, edit ratio and the displayed resume calculated on request, never stored.
- 11 Mark as Applied and Submitted Resume (2026-11-19): `POST /applications/{id}/apply` is the only way from Saved to Applied, saving a snapshot of the base resume (or pointing at an approved tailored resume) in `submitted_resume_id`, and the API returns the three workflow steps, shown as a strip and a Mark as applied section.
- 12 Example Retrieval (2026-11-19): before tailoring, a full-text search over `applications.posting_tsv` finds up to 3 past approved tailored resumes, which fill the prompt's examples section and are logged in `ai_calls.retrieved_example_ids`, and the section header shows "N past examples used".
- 13 Seed Data (2026-11-19): `python -m scripts.seed` (`make seed`, `--reset` to wipe) fills an empty database in one transaction with about 40 fictional applications, valid backdated timelines, analyses, tailored resumes and `seed`-model `ai_calls` rows shaped to the Insights screenshot, from a pure fixed-seed planner.
- 14 Metrics Endpoints (2026-11-19): `GET /metrics/pipeline` and `GET /metrics/ai` return the funnel, time in stage, response rates, stale count and per-prompt-version AI outcomes, edit ratio, flags, tokens, cost and latency, all calculated on request from the logs and read-only.
- 15 Insights Page (2026-11-19): `/insights` shows stat tiles, a Recharts funnel and tables for time in stage, tailored vs base resume and AI calls by feature, prompt version and model, from the two metrics endpoints, with loading, empty and error states per section and a wide AI table that scrolls inside its card.
- 16 Prompt Eval (2026-11-19): `make eval` runs the real model on four fixtures through `analyze()` and `tailor()`, scores each draft with the guardrail and keyword coverage (no employer, title, dates or number flags, no forbidden skill, coverage not lower than the base resume) and writes a results file named with the prompt versions and model, with no database session.
- 17 README and AI Workflow Write-Up (2026-11-19): README, architecture and demo docs, the AI workflow write-up and a measured `tailor_resume` v2 prompt that only the eval uses, with the demo verified on a clean checkout.
- 09a Guardrail Markdown Fix (2026-11-20): `_normalize()` removes `**` before the guardrail compares text, so a partly bold employer, title or skill in the base resume is found; stored flags do not change.
