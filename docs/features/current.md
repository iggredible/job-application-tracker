# Current Feature

## Status

<!-- Not started | Planned | In progress | Completed -->

Not started

## Goals

<!-- What the spec requires, as bullets. -->

## Decisions

<!-- Choices made while planning or building, with the reason. -->

## Notes

<!-- Constraints, references and anything the next session needs. -->

- To do by hand: download one PDF on macOS and compare it with the script's own output.
- Still to do from feature 19, with the Anthropic settings in `.env`: `make eval-intake`, then `make eval ARGS=--analysis=v2` compared with `make eval`.
- Storybank bullets (`.claude/prds/one-day-rag-slice.html`): migration `0014` must be applied to the dev database, and `make bullets` had not been run against the real model as of 2026-12-23.
- Feature 21, not yet run against a real model as of 2026-12-31: `make eval-stories` (all 12 runs must pass), the comparison on 3 real applications and the 45 second paste-to-draft timing. Migration `0015` must be applied to the dev database.
- Feature 21, open review findings: a lowercase `story-1` written by the model reaches the Markdown and PDF; editing a job's title or dates drops its bullets from "From your stories"; the eval script's end-to-end test is loose; `CLAUDE.md`, `project-overview.md` and `AI_WORKFLOW.md` still have "only" wording about stories.
- Feature 21 browser check (2026-12-31, fake AI, scratch database): the spec's five cases behaved, with no console errors.

## Tailoring prompt v3 (2026-12-29)

A fix outside the feature specs, on `fix/tailor-no-missing-skills`. v1 drafts ended the summary with "Does not list direct experience with ...".

- The app now runs `tailor_resume` v3: v1 plus one rule. The eval also fails a draft that says what the candidate lacks.
- `make eval`: v3 3 of 4, v1 3 of 4; `frontend-react` drops coverage on both. The fixtures did not reproduce the sentence.
- Replay of the failing case, 3 runs each: v1 wrote the sentence 3 times, v3 none.
- v3 wrote "(Contract via TEKsystems)" into one job title, which the guardrail flagged. The app now runs v4, which keeps a title as one unbroken piece of the base resume and gives such a note as a bullet. `make eval`: 3 of 4, same failure as before. Replay, 3 runs: no flags, note kept.
- Open: drafts drop some skills and the "Earlier" line.
- Approved drafts from v1 that hold the sentence (resume 49 in the dev database) can still be retrieved as examples.

## Keyword wording (tailor_resume v5)

A fix outside the feature specs, on `fix/tailor-keep-keyword-wording`. The eval's `frontend-react` lost coverage because drafts turned "accessibility" into "accessible", which whole-word matching does not count.

- The app now runs `tailor_resume` v5: v4 plus one rule to keep the base resume's keyword wording.
- `frontend-react` passed 11 of 18 runs on v5 and 0 of 5 on v4. It is better, not fixed.
- No unsupported-skill flags in 13 full runs on v5. The other three fixtures passed.
- Rejected wording: "every keyword must appear" passed 10 of 10 but added skills the resume lacks in 2 drafts. Adding "never a reason to add a skill" to it dropped `frontend-react` to 1 of 10.
- Open: a deterministic check that lists keywords a draft lost would catch the remaining cases.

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
- 18.1 pgvector Setup (2026-12-04): pgvector and voyageai dependencies, migration 0011 enabling the `vector` extension, the `pgvector/pgvector:pg16` CI image, Voyage settings, a `make setup` check for the extension, and tests for the extension and for `voyageai` imports only in `app/ai/`.
- Storybank bullets (2026-12-23): `make bullets`, `make approve` and `make reject` write and decide resume bullets from the base resume and retrieved stories, and `make eval-facts` checks that each bullet traces to its sources (3 of 3 passed).
- 19 Paste Intake (2026-12-29): `POST /applications/intake` turns a pasted job page into an application with a draft analysis, tailoring then starts by itself, and one approval covers the resume and the analysis behind it.
- 20 Resume PDF (2026-12-29): `GET /resumes/{id}/pdf` prints a draft or approved tailored resume with the user's stylesheet and headless Chrome, and a Download PDF button shows the page count.
- 18.2 to 18.10 (2026-12-07): not built. The storybank slice replaced them, so they do not block later features.
- 21 Stories in the First Draft (2026-12-31): tailoring adds up to 5 close storybank stories to the base resume (`tailor_resume` v6), checks the draft against the stories each bullet cites, saves them on the resume and lists the bullets they shaped.
