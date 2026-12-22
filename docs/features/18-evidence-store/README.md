# 18 Evidence Store

## Overview

A library of the user's own documents (brag docs, STAR stories, past Q&A, opinions, notes) that the app can search by keyword and by meaning. This is Day 1 of the AI features plan: upload a document, split it into passages, embed each passage with Voyage AI, store the passages with a keyword index and a vector, then search both ways and merge the results.

It is the embedding and hybrid search upgrade described in `docs/project-overview.md` (AI Design: Retrieval, Later improvements), applied to a new kind of content. It is built as ten small specs so each one can be planned, tested and reviewed on its own, with `/feature load 18.N` in order.

## What the store does

- Users upload documents as Markdown or plain text. Each has a title, a kind (`brag`, `star`, `qa`, `opinion`, `notes`) and an optional employer.
- Each document is split into passages by heading, so one STAR story is one passage. Passages are embedded with Voyage AI and stored in Postgres with pgvector, plus a generated `tsvector`.
- Editing a document re-embeds only passages whose text changed (content hash). Removed passages are marked inactive and never deleted, so later citations stay valid.
- Hybrid search runs vector search (cosine) and full-text search, then merges them with reciprocal rank fusion (k = 60), behind an `EvidenceRetriever` Protocol like `ExampleRetriever`.
- Every embedding call goes through a wrapper in `app/ai/` and is logged to `ai_calls` with a new feature value `embedding`.
- A new `/evidence` page: upload, list, passage view, test search.
- Seed data gets fictional evidence. A backfill command embeds passages that have no vector.

## Out of scope for 18

- Using evidence in tailoring
- Citations
- The LLM judge

`CLAUDE.md` still says the base resume is the only source of facts. Nothing in this feature changes that: evidence is stored, searched and shown, and never reaches a prompt. A later feature (grounded line tailoring) will change that rule and needs its own plan.

## Order

Build in this order. Each spec builds on code that exists today (features 01 to 17 and 09a) and leaves `make test` and `make lint` green. Migration numbers assume the current head is `0010`; confirm with `alembic heads` when planning.

| # | Spec | What it delivers |
| --- | --- | --- |
| 18.1 | `18.1-pgvector-setup-spec.md` | pgvector and voyageai packages, `vector` extension (migration 0011), CI image, config |
| 18.2 | `18.2-documents-table-spec.md` | `documents` table and repository (0012) |
| 18.3 | `18.3-evidence-passages-table-spec.md` | `evidence_chunks` table with keyword and vector indexes (0013) |
| 18.4 | `18.4-passage-splitting-spec.md` | Pure `split_into_passages()` |
| 18.5 | `18.5-embeddings-client-spec.md` | `EmbeddingClient`, Voyage client, fake, `ai_calls` logging (0014) |
| 18.6 | `18.6-document-upload-spec.md` | `POST` and `GET /documents`, employer guardrail |
| 18.7 | `18.7-document-edit-remove-spec.md` | `PUT` and `DELETE /documents/{id}`, re-embed only what changed |
| 18.8 | `18.8-hybrid-search-spec.md` | `HybridEvidenceRetriever`, `rrf_merge` |
| 18.9 | `18.9-evidence-page-spec.md` | `GET /evidence/search` and the `/evidence` page |
| 18.10 | `18.10-seed-and-backfill-spec.md` | Seed evidence, `make embed-backfill` |

## Shared decisions

Already made, so Claude Code does not ask:

1. **`pgvector` and `voyageai` are approved dependencies.** Add them to the Approved Packages table in `docs/project-overview.md` (18.1).
2. **Uploads are sent as JSON text.** The browser reads the `.md` or `.txt` file, so no multipart dependency is needed.
3. **Layering holds.** `api/ -> services/ -> repositories/ -> models/`. Splitting, fusion and the employer check are pure functions in `services/`. SQL lives in `repositories/`. The Voyage client lives in `app/ai/` and is the only place that imports `voyageai` (an architecture test enforces it).
4. **Embedding calls are logged.** One `ai_calls` row per API request, feature `embedding`, through the existing log sink. The row stores the request and the count and dimensions, never the vectors. The embedding rows must not count as failures in `GET /metrics/ai`.
5. **Soft delete only.** Documents and passages have an `active` flag. Nothing in the evidence store is hard-deleted.
6. **Hashing.** A passage's `content_hash` is the sha256 of its text with whitespace collapsed, so reflowing lines does not change it.
7. **Employer rule.** `star` and `brag` passages must have an employer, and every employer given must appear in the base resume, using the same normalizer and whole-phrase matching as `services/guardrail.py`. The check runs before any embedding call, so a bad upload costs nothing.
8. **Tests make no network call.** `FakeEmbeddingClient` writes through the same log sink, as `FakeAIClient` does.
9. **Stored versus calculated.** Passage text, hash, embedding and model are stored. Search ranks, scores and counts are calculated on request.
10. **Update `docs/architecture.md` and `docs/features/current.md`** at the end of each spec, as the definition of done requires. Task 0 itself leaves `current.md` alone; `/feature load 18.1` fills it.

## Definition of done for each spec

The project's definition of done applies: tests first, `make test` and `make lint` pass, new endpoints correct in `/docs`, `current.md` updated. Spec 18.9 also needs the browser check with the Playwright MCP.
