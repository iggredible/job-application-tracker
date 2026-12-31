# Current Feature: 21 Stories in the First Draft

## Status

<!-- Not started | Planned | In progress | Completed -->

Planned

## Goals

<!-- What the spec requires, as bullets. -->

The tailored resume uses the base resume plus the closest storybank stories, and the page shows which bullets each story shaped.

### Finding stories

- The search uses the application's posting text, through the existing `VectorStoryRetriever` and its 0.65 distance cutoff
- At most 5 stories, and only those whose employer is on the base resume (`eligible_stories()`). A story with no employer is left out
- With no saved stories, no search request is made
- A missing Voyage key, an error, or a search over 10 seconds never blocks the draft. It is written from the base resume, and one line on the page says why stories were not used (none saved, none close enough, or the search failed)

### Writing the draft

- New prompt `tailor_resume` v6: v5 plus the stories and the rules for them. Its output has its own schema, in which each bullet has its text and the ids of the stories it used
- With no story to use, the app runs v5 exactly as today, with the same request to the model
- A story supports only bullets under its own employer. Titles, employers, dates and the summary come from the base resume alone
- A skill may be listed when the base resume or one of the given stories names it
- When a story and the base resume disagree, the base resume's version is used, and no question is asked
- Story ids never appear in the Markdown or the PDF

### Checking the draft

- Code drops a story id the model was not given, or one from another employer
- The guardrail accepts a number or a keyword in a bullet when the base resume or a story cited by that bullet has it. Everything else is flagged as today
- A line the user changed or added is checked against the base resume and every story used in the draft

### Saving

- One migration adds one JSONB column to `resumes`: the stories given to the model, copied as they were, and the reason when none was used. It is written once, when the draft is created. Editing a story later never changes an old draft's sources or flags
- Drafts saved before this feature still open, with the same flags
- A failed draft call saves nothing, as today

### On the page

- A "From your stories" list in the Tailored resume section shows each bullet that used a story and is still in the text as generated, with the story's title. Clicking the title shows the story as it was given to the model

### Eval

- `make eval-stories` runs the sample stories and the seed resume against the real model: the three postings in `evals/jds/` and one new unrelated posting, 3 times each. Run by hand; it opens no database session
- Every run must have no unsupported number, employer, title or date, no forbidden skill, and no story used under another job
- Payments backend uses the latency story and never states the story's 30% cloud saving (the resume says 22%). Release engineering uses the Docker and GitHub Actions story. Kubernetes platform claims no Kubernetes, Helm or Terraform. The unrelated posting finds no story and runs v5
- Keyword coverage is reported beside a v5 draft of the same posting. A drop is reported and does not fail the run
- `make eval` and `make eval-facts` keep working unchanged

### Rules and docs

- `CLAUDE.md`, `docs/project-overview.md` and `docs/architecture.md` say that resume tailoring uses the base resume first, then the stories found for the posting
- No new dependency

### Tests

- A number from a cited story is accepted. The same number is flagged when the bullet cites no story, or a story from another employer
- A made-up story id is dropped, and no id reaches the Markdown
- Editing a story after the draft changes nothing on that draft
- With no story to use, the request sent to the model equals today's
- A failed or slow search still saves the draft, with its reason
- The eval's checker fails a draft with the planted 30%, one with an invented number, and one with a story under the wrong job

## Decisions

<!-- Choices made while planning or building, with the reason. -->

- A skill named only by a given story is accepted in the skills list: the spec says it may be listed.
- Search every story within the distance cutoff, filter by employer, then keep the closest 5, so other employers' stories do not use up the limit.
- A fourth reason covers close stories that are all from employers not on the resume: none of the spec's three fits.
- The prompt names stories `STORY-12`, not `S12`, so code can strip a leaked id without deleting "S3" the AWS service.
- The eval's unrelated posting sits outside `evals/jds/`, because `make eval-facts` reads every file there.
- `eval-stories` runs `analyze()` once per posting for keywords, and one v5 draft per posting for the coverage comparison.
- "Written once" for `story_sources` is enforced by code, with no new database trigger.
- v6 bullet rule (user's choice): a story and a bullet about the same achievement are merged, keeping the bullet's numbers.
- v6 bullet rule (user's choice): a story bullet replaces an existing one only if clearly more relevant to the posting; otherwise it may be added.
- No limit on bullets per job (user's choice): a job with 2 bullets may grow to 3 or 4.
- `content_json` keeps the v6 output with bad story ids removed; the "From your stories" list is calculated from it on request.

## Notes

<!-- Constraints, references and anything the next session needs. -->

Spec: `docs/features/21-stories-in-draft-spec.md`. It names no screenshot.

### Browser check

| Case | Expected |
| --- | --- |
| Stories match | The bullets list their stories |
| No stories saved | Draft from the base resume, with the reason shown |
| No Voyage key, or Voyage fails | Same, and no error page |
| Edit a bullet to add an invented number | It is flagged after saving |
| Reload, approve, download the PDF | The sources are still there, and the PDF has no ids |

### Before merging, by hand

- `make eval-stories` passes in all 12 runs
- On 3 real applications that already have a draft, save the old PDF, click Tailor again and compare. At least 2 of 3 need fewer corrections, and none has a false claim
- Time one new paste. The target is 45 seconds from paste to draft

### Out of scope

- The list of unsupported requirements (feature 22)
- Filling a gap or rewriting one line from the page, and question answers
- Adding or loading stories in the web app
- Any change to `make bullets`

### References

- `docs/features/08-tailored-draft-spec.md`, `docs/features/09-guardrail-spec.md`, `docs/features/19-paste-intake-spec.md`
- `docs/architecture.md` (Bullets from the storybank)
- Code the spec builds on: `backend/app/services/story_retrieval.py` (`VectorStoryRetriever`, `MAX_DISTANCE`), `backend/app/services/story_bullets.py` (`eligible_stories()`)

### Carried over from earlier work

- To do by hand: download one PDF on macOS and compare it with the script's own output.
- Still to do from feature 19, with the Anthropic settings in `.env`: `make eval-intake`, then `make eval ARGS=--analysis=v2` compared with `make eval`.
- Storybank bullets (`.claude/prds/one-day-rag-slice.html`): migration `0014` must be applied to the dev database, and `make bullets` had not been run against the real model as of 2026-12-23.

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
