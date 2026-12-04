# 18 Evidence Store

## Overview

A place to keep the user's own supporting documents (project write-ups, performance reviews, certifications, notes) next to the base resume, split into searchable passages, and to find the right passages for a topic with hybrid search (PostgreSQL full-text search plus pgvector similarity, merged by reciprocal rank fusion).

This is the "embedding search" and "hybrid search" upgrade described in `docs/project-overview.md` (AI Design: Retrieval, Later improvements), applied to a new kind of content. It is built as ten small specs so each one can be planned, tested and reviewed on its own.

## Scope

In scope:

- Enable pgvector and fit it into setup, tests and CI
- `documents` and `evidence_passages` tables
- Deterministic passage splitting
- An embeddings client behind an interface, with a fake for tests
- Upload, edit and remove documents
- Hybrid search over passages
- An Evidence page: list, upload, edit, remove, search
- Seed documents and a backfill command for missing embeddings

Out of scope (each needs its own spec first):

- **Using evidence in tailoring.** `CLAUDE.md` says the base resume is the only source of facts. Nothing in this feature changes that. Evidence is stored, searched and shown to the user, and never reaches a prompt. Allowing it into `tailor_resume` is a rule change that the guardrail, the eval and `CLAUDE.md` would all have to follow.
- Replacing `FullTextRetriever` for past tailored resumes (feature 12). It stays as it is. The hybrid search built here is a separate service over a separate table, so a later spec can reuse its fusion code.
- PDF, Word or HTML upload and OCR. Text and Markdown only.
- Re-ranking with an LLM, chunk overlap, per-user data, sharing, authentication.

## Order

Build in this order. Each spec lists what it needs from the earlier ones.

| # | Spec | What it delivers | Needs |
| --- | --- | --- | --- |
| 18.1 | `18.1-pgvector-setup-spec.md` | Extension, Python adapter, local and CI setup | decision on the new dependency |
| 18.2 | `18.2-documents-table-spec.md` | `documents` table, model, repository | 18.1 |
| 18.3 | `18.3-evidence-passages-table-spec.md` | `evidence_passages` table with a `vector` column | 18.2, embeddings model and dimension settled |
| 18.4 | `18.4-passage-splitting-spec.md` | Pure `split_into_passages()` | none (can be built any time before 18.6) |
| 18.5 | `18.5-embeddings-client-spec.md` | `EmbeddingsClient` interface, real client, fake | decision on provider |
| 18.6 | `18.6-document-upload-spec.md` | `POST /evidence/documents` | 18.2 to 18.5 |
| 18.7 | `18.7-document-edit-remove-spec.md` | `PUT` and `DELETE` for a document | 18.6 |
| 18.8 | `18.8-hybrid-search-spec.md` | `GET /evidence/search` | 18.6 |
| 18.9 | `18.9-evidence-page-spec.md` | The `/evidence` page | 18.6 to 18.8 |
| 18.10 | `18.10-seed-and-backfill-spec.md` | Seed documents, `scripts.backfill_embeddings` | 18.8 |

18.4 and 18.5 have no database dependency, so they can be built before 18.2 and 18.3 if that is easier. Do not start 18.3 before the dimension in decision 3 below is settled, because the column type depends on it.

## Shared decisions

These apply to every spec in this folder. A spec only restates one when it needs the detail.

1. **Layers follow the existing rules.** `api/ -> services/ -> repositories/ -> models/`. Passage splitting, fusion and every other decision live in `services/`. SQL, including the vector and full-text queries, lives in `repositories/`. The embeddings client lives in `ai/`.
2. **Evidence never changes what the AI is told.** No prompt, no `ai_calls` row and no guardrail input reads `documents` or `evidence_passages`. An architecture test (18.8) fails if anything in `ai/prompts/` or `services/generation.py` imports the evidence code.
3. **Embeddings model and dimension.** One model and one fixed dimension for the whole table, set in configuration and checked on every write. pgvector's HNSW index supports up to 2,000 dimensions for the `vector` type, so the model must produce 2,000 or fewer. The dimension is written into the 18.3 migration. Changing the model later is a new migration plus a re-embed (18.10).
4. **Embeddings are not LLM calls.** They have no prompt, no structured output and no stop reason, so they do not go through the `AIClient` wrapper and do not write `ai_calls` rows. The embeddings client logs one structured log line per request (model, input count, duration, outcome). Tests inject a fake and make no network call. Confirm this reading of the "every LLM call" rule when 18.5 is planned.
5. **Stored versus calculated.** Passage text and its embedding are data and are stored. A document's passage count, the number of passages still missing an embedding, a search score and a rank are calculated on request and never stored.
6. **Embeddings are written once.** A passage's `embedding` and `embedding_model` are set when the row is created or by the backfill. Editing a document replaces its passages instead of updating them.
7. **A missing embedding is allowed.** `evidence_passages.embedding` is nullable. Seed data has none (the seed makes no AI calls), and a model change leaves old rows stale until the backfill runs. Search treats such rows as full-text-only candidates, and NULL vectors are not indexed by HNSW anyway.
8. **No file upload endpoint.** `python-multipart` is not an approved package. The page reads a `.md` or `.txt` file in the browser and sends the text in a JSON body.
9. **No foreign key from other tables to passages.** If a later feature records which passages it used, it stores ids the way `ai_calls.retrieved_example_ids` does, so deleting a document never has to rewrite history.
10. **Single user.** No ownership column and no access rules.

## Needs approval before building

`CLAUDE.md` says to ask before adding a dependency that the project overview does not list. These are not listed:

| Item | Where it is needed | Notes |
| --- | --- | --- |
| `pgvector` Python package | 18.1 | SQLAlchemy `VECTOR` type and psycopg 3 `register_vector` |
| pgvector PostgreSQL extension | 18.1 | Installed locally and in the CI Postgres image. Added to the prerequisites in the project `README.md` |
| An embeddings provider and its client | 18.5 | Anthropic offers no embeddings model. Candidate: Voyage AI, which Anthropic's docs point to. Needs a key and either its SDK or `httpx` as a runtime dependency (`httpx` is currently dev-only) |
| `EMBEDDINGS_API_KEY`, `EMBEDDINGS_MODEL`, `EMBEDDINGS_DIMENSIONS` | 18.5 | Added to `.env.example`. Never sent to the frontend |

## Definition of done for each spec

The project's definition of done applies to every spec here: tests first, `make test` and `make lint` pass, new endpoints correct in `/docs`, `docs/features/current.md` updated. Spec 18.9 (the page) also needs the browser check with the Playwright MCP.

## Open questions

- Which embeddings provider, model and dimension (decision 3, 18.5)?
- Should a later spec let evidence feed tailoring? If yes, the base-resume-only rule, the guardrail and the eval all change, so it needs its own plan.
- Is a `kind` list of four values enough (18.2)?
