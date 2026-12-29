# Job Application Tracker

Tracks job applications through a hiring pipeline, analyzes postings, and tailors a base resume with AI. A person approves every AI output.

- **Track.** One list of applications, an enforced stage pipeline (Saved, Applied, Screening, Interviewing, Offer, Accepted, Rejected, Withdrawn) and an append-only timeline for each.
- **Paste.** Copy a whole job page, menus and all, and click once. The AI finds the company, the role and the posting, and a tailored draft starts by itself. One approval covers the draft and the analysis behind it.
- **Analyze.** The AI reads a pasted job posting and returns requirements and keywords. Code measures how many keywords the base resume already covers.
- **Tailor.** The AI rewrites the base resume for one posting. A deterministic guardrail flags any employer, title, date, number, skill or keyword that the base resume does not contain. The user edits the draft, then approves or rejects it.
- **Download.** One click turns the resume into a PDF and says how many pages it has.
- **Measure.** An Insights page shows the funnel, time in stage, response rates and how each prompt version performs, all calculated from the event logs.

This is a single-user app with no authentication.

Related links:
- [docs/AI_WORKFLOW.md](docs/AI_WORKFLOW.md): how it was built with Claude Code, thoughts about agentic workflow
- [docs/project-overview.md](docs/project-overview.md): about the project
- [docs/architecture.md](docs/architecture.md): architecture

Some screenshots:

![Applications list](docs/screenshots/applications-list.png)

![Application detail page, step 3](/docs/screenshots/detail-step-3.png)

## Prerequisites

- Python 3.12 (uv installs it if missing)
- [uv](https://docs.astral.sh/uv/)
- Node.js
- PostgreSQL 16, running locally
- [pgvector](https://github.com/pgvector/pgvector) for PostgreSQL 16. Homebrew's `pgvector` currently ships only for PostgreSQL 18 and later, so `brew install pgvector` does not work with 16. Build it from source against your 16 install. In a checkout of the pgvector repository, run `make PG_CONFIG=/opt/homebrew/opt/postgresql@16/bin/pg_config` and then `make install PG_CONFIG=/opt/homebrew/opt/postgresql@16/bin/pg_config` (change the path to your `pg_config`). `make setup` stops with a message if the extension is missing. Creating it also needs a database role that may create extensions
- Google Chrome and the Open Sans and Inter fonts, for the resume PDF only. Chrome is found by itself; set `CHROME_PATH` in `.env` to use another one. Without the fonts the PDF falls back to Arial or a similar font, and its length can change

## Commands

```bash
make setup   # create the dev and test databases, run migrations, install dependencies
make dev     # start the API (port 8000) and the web app (port 5173)
make seed    # fill an empty dev database with about 40 fictional applications (make seed ARGS=--reset wipes it first)
make test    # backend and frontend tests
make lint    # backend and frontend lint
make eval    # run the prompt eval against the real model (costs money, run by hand)
make eval-intake   # check that the posting is found in messy pasted pages (costs money, run by hand)
```

`make setup` copies `.env.example` to `.env` if there is no `.env`. Put `ANTHROPIC_API_KEY` and `ANTHROPIC_MODEL` there; `.env` is not committed. Analyzing and tailoring need them. Everything else, including `make seed` and `make test`, works without them, and no test makes a network call.

The web app proxies `/api/*` to the API and strips the `/api` prefix. API docs are at <http://localhost:8000/docs>.

To try the app, follow [docs/demo.md](docs/demo.md).

## Tailoring from storybanks (RAG)

Writes resume bullets for a posting from the base resume (the primary source) and your own stories. Save a base resume first, and set `VOYAGE_API_KEY` and `EMBEDDING_MODEL` in `.env` alongside the Anthropic settings.

1. **Load and embed.** `make stories DIR=backend/stories/sample` reads Markdown, one `## ` heading per story with an optional `Employer:` line, and embeds new stories. Keep real ones in `backend/stories/mine/`, which git ignores.
2. **Retrieve.** `make match JD=posting.txt` previews up to 5 stories within cosine distance 0.65.
3. **Settle disagreements.** `make bullets JD=posting.txt` retrieves again, drops stories whose employer is not on the resume, and asks which to use when the resume and a story disagree. Enter picks the resume.
4. **Generate.** The same command writes the bullets with their source ids. Code drops and flags invalid ids, then saves a draft.
5. **Approve.** `make approve ID=1` or `make reject ID=1`.
6. **Fact-check.** `make eval-facts` runs the pipeline on three saved postings, using the sample stories and seed resume, not your drafts. Code checks sources, numbers, employers, disputed facts and forbidden skills.

### Latest results

[2026-12-23](backend/evals/results/fact_check_v1_claude-sonnet-5-5.json), `claude-sonnet-5-5`, v1 prompts: **3 of 3 postings passed**, about $0.04 in model calls (embeddings not counted). The planted 22% vs 30% cloud-spend disagreement was caught in both postings that retrieved that story.

This is one run. The check cannot see invented skills, employers no source names, or a disputed fact reworded without its numbers.

### What broke

- Voyage allows 3 requests a minute without a payment method, and calls failed with `RateLimitError`. The eval now embeds all postings in one request.
- Vector search returns its nearest stories even for an unrelated posting, hence the distance cutoff. It needs rechecking if the embedding model changes.
- Homebrew's `pgvector` does not ship for PostgreSQL 16, so it is built from source (see Prerequisites).

### What's next

Not built, from the [PRD](.claude/prds/one-day-rag-slice.html):

- Storybanks for answering interview questions
- Checks for AI-sounding wording or page length
- Chrome extension
- Hosted database
- MCP server
- Evidence store specs 18.1 to 18.10, keyword or combined search, AI judge, agent, deployment
- An input screen

## Out of scope

- Authentication or multiple users
- Scraping postings from a URL (paste the text)
- Uploading or parsing resume PDFs (Markdown only)
- Email or calendar integration
- Payments
- Docker and deployment
- External observability stacks (Prometheus, Grafana, Datadog)
- Resume export other than PDF and Markdown
- Deleting applications, and undoing a terminal stage (a mistake is corrected with a note)
- Re-running an analysis automatically when the posting text is edited
