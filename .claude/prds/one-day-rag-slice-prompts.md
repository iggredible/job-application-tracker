# Build prompts: tailoring from storybanks

PRD: `.claude/prds/one-day-rag-slice.html` (approved 2026-12-22). Run one prompt at a time, in order, on top of feature 18.1. Where a prompt and the PRD disagree, the PRD wins.

Already done in 18.1: the `pgvector` and `voyageai` dependencies, migration `0011` (the `vector` extension), the CI image, `VOYAGE_API_KEY` and `EMBEDDING_MODEL`, and the README prerequisite.

## 1. Add the stories table

```
Plan first and wait for my approval. Read .claude/prds/one-day-rag-slice.html.

Add a table for storybank entries ("stories"), one embedding each, no chunking. A story may or may not follow the STAR format. Stories are not tied to resumes.
- Migration 0012 (down_revision 0011): table stories with id, title, employer (nullable), text, content_hash, embedding vector(1024) nullable, embedding_model nullable, created_at. HNSW index on embedding with vector_cosine_ops.
- app/models/story.py and app/repositories/stories.py (add, get_many, list_all, set_embedding).
- Register the pgvector type on psycopg connections. It must tolerate a database that is not migrated yet.
- Add EMBEDDING_DIMENSIONS = 1024 beside MODEL_PRICES.
Do not add pgvector setup again: 18.1 did it.
Done when: tests insert a story, a cosine nearest-neighbour query returns the closest of three hand-made vectors, truncate_all() empties the table, and make test and make lint pass.
```

## 2. Load and embed the storybank

```
Plan first and wait for my approval. Read .claude/prds/one-day-rag-slice.html.

Embed stories through one logged wrapper, and load them from Markdown.
- AIFeature.EMBEDDING = "embedding" plus a migration adding the enum value. Embedding rows must not count as failures in GET /metrics/ai.
- app/ai/embeddings.py: EmbeddingClient Protocol and VoyageEmbeddingClient (model from EMBEDDING_MODEL, to be voyage-4; input_type "document" or "query"), logging one AICallRecord per request through the existing LogSink, with no vectors in response_json. FakeEmbeddingClient in tests/fakes.py with stable hash-based vectors.
- scripts/load_stories.py and `make stories DIR=...`: read every .md file in DIR. Each `## ` heading starts one story (title = heading; an optional `Employer:` line sets the employer). Do not require STAR sections. Insert new stories, skip unchanged ones by content_hash, embed the new ones in one batch. If embedding fails, show the error and leave the command safe to rerun.
- backend/stories/sample/: 6 made-up stories for the seed person, some in STAR format and some not. Include one whose number disagrees with the seed base resume, for testing. Add backend/stories/mine/ to .gitignore.
Done when: tests with the fake client load the samples into 6 stories with embeddings and one ai_calls row, loading again embeds nothing, and make test and make lint pass.
```

## 3. Retrieve stories for a job posting

```
Plan first and wait for my approval. Read .claude/prds/one-day-rag-slice.html.

Find the stories that best match a job posting.
- StoryRepository.nearest(vector, limit): cosine distance, stories with an embedding only, ties broken by id.
- app/services/story_retrieval.py: StoryRetriever Protocol and VectorStoryRetriever(repo, embedding_client).find(posting, limit=5), embedding with input_type "query". Returns stories with their distance.
- An empty or whitespace-only posting is refused with a short message, before any embedding call.
- `make match JD=path/to/posting.txt` prints the top 5: title, employer, distance.
- An empty storybank returns an empty list, not an error.
Done when: tests with controlled fake vectors show the expected story ranks first, cover the empty posting and empty storybank, and make test and make lint pass.
```

## 4. Generate, save and review bullets

```
Plan first and wait for my approval. Read .claude/prds/one-day-rag-slice.html.

Write tailored resume bullets from the base resume (the primary source) and the retrieved stories.
- Update the rule in CLAUDE.md and docs/project-overview.md: the base resume is the primary source of facts and the storybank is an added one, for these bullets only. The existing resume tailoring is unchanged.
- Sources: each base resume bullet gets an id like R3 and keeps its employer; each story gets an id like S3.
- Disagreements first: a separate model call lists facts where the resume and a retrieved story disagree. For each, `make bullets` shows both versions and asks which to use. Enter picks the resume. Skip the call when no story was retrieved.
- app/ai/prompts/story_bullets.py v1: the posting in <posting>, the resume in <resume>, stories in <stories>, my choices in <decisions>; all treated as data. Rules: use only facts from the sources; every bullet lists the source ids it relies on; never add stories, skills, numbers, employers, tools or titles not in those sources; never state the version of a disputed fact that I did not pick; 4 to 6 bullets; keep some existing resume bullets.
- app/ai/schemas.py: StoryBullet {text, source_ids} and StoryBullets {bullets}, plus a schema for the disagreements.
- services/generation.py: a pure function like tailor(), logging retrieved story ids in retrieved_example_ids. Add the new AIFeature values.
- Code drops any cited source id that was not given to the model, and flags that bullet.
- Save the result as a draft in a new table (with its migration): posting, bullets, flags, decisions, ai_call_id, status, created_at, reviewed_at. Only a user action approves or rejects: `make approve ID=...` and `make reject ID=...`.
- `make bullets JD=path` prints each bullet as plain text with its source ids, then the cited stories' titles and the cited resume lines, then the draft id. If no story is cited, say that no stories were used.
- An empty posting is refused before any call. If a model or embedding call fails, show the error, save no draft, and leave the command safe to rerun.
Done when: tests with the fake clients cover the output, an invented source id, a disagreement with each answer, resume-only output with an empty storybank, the empty posting, a failed call saving nothing, and approve and reject; make test and make lint pass.
```

## 5. Fact-check eval

```
Plan first and wait for my approval. Read .claude/prds/one-day-rag-slice.html.

An eval that checks every bullet traces to its sources.
- backend/evals/jds/: 3 saved job postings, one asking for a skill that neither the resume nor any sample story has.
- evals/fact_check.py: pure check(bullets, sources, decisions) -> list of failures. A bullet fails if it cites no source, cites one it was not given, contains a number or employer not found in the sources it cites, or states a version of a disputed fact that was not picked. Reuse the normalizer and whole-word matching in services/guardrail.py.
- evals/run_fact_check.py and `make eval-facts`: for each posting, retrieve, generate with the real model, check, and print PASS or FAIL with reasons. It asks no questions: disagreements go to the resume. It saves no draft and uses InMemoryLogSink like evals/run.py. Write evals/results/fact_check_<prompt version>_<model>.json. Exit 1 if any fails.
Done when: unit tests cover each failure kind with hand-made bullets, and make test and make lint pass. I run the real eval by hand.
```

## 6. README section

```
Add a README section "Tailoring from storybanks (RAG)": how it works (load, embed, retrieve, settle disagreements, generate, approve, fact-check, with the make commands), the latest results from evals/results, what broke while building it, and what's next (the "Not doing" list in .claude/prds/one-day-rag-slice.html). Under 400 words. No code changes.
```
