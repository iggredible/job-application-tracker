DEV_DB := job_tracker
TEST_DB := job_tracker_test

.PHONY: setup dev test lint seed eval eval-facts eval-intake eval-stories stories match bullets approve reject

# Create the dev and test databases, run migrations, install dependencies.
setup:
	@test -f .env || { cp .env.example .env && echo "Created .env from .env.example"; }
	@psql -qtA postgres -c "SELECT 1 FROM pg_available_extensions WHERE name = 'vector'" | grep -q 1 || { \
		echo "pgvector is not installed on this PostgreSQL server (see Prerequisites in the README)."; \
		echo "Creating the extension also needs a database role that is allowed to create extensions."; \
		exit 1; \
	}
	@for db in $(DEV_DB) $(TEST_DB); do \
		if psql -lqt postgres | cut -d '|' -f 1 | grep -qw $$db; then \
			echo "Database $$db already exists"; \
		else \
			createdb $$db && echo "Created database $$db"; \
		fi; \
	done
	cd backend && uv sync
	cd frontend && npm install
	cd backend && uv run alembic upgrade head

# Start the api and web processes from the Procfile.
dev:
	uv run --project backend honcho start

# Fill an empty dev database with sample data. `make seed ARGS=--reset` wipes it first.
seed:
	cd backend && uv run python -m scripts.seed $(ARGS)

# Load storybank stories from the .md files in DIR. Embeds new ones, which costs money and
# needs VOYAGE_API_KEY and EMBEDDING_MODEL in .env.
stories:
	@test -n "$(DIR)" || { echo "Usage: make stories DIR=path/to/folder"; exit 1; }
	dir=$$(cd "$(DIR)" && pwd) && cd backend && uv run python -m scripts.load_stories "$$dir"

# Print up to 5 stories that match the job posting in the file JD. Embeds the posting, which costs
# money and needs VOYAGE_API_KEY and EMBEDDING_MODEL in .env.
match:
	@test -n "$(JD)" || { echo "Usage: make match JD=path/to/posting.txt"; exit 1; }
	jd=$$(realpath "$(JD)") && cd backend && uv run python -m scripts.match_stories "$$jd"

# Write resume bullets for the posting in the file JD from the base resume and the storybank, and
# save them as a draft. Costs money; needs the Anthropic and Voyage settings in .env.
bullets:
	@test -n "$(JD)" || { echo "Usage: make bullets JD=path/to/posting.txt"; exit 1; }
	@jd=$$(realpath "$(JD)") && cd backend && uv run python -m scripts.write_bullets "$$jd"

# Approve or reject a draft written by `make bullets`.
approve reject:
	@test -n "$(ID)" || { echo "Usage: make $@ ID=1"; exit 1; }
	@cd backend && uv run python -m scripts.review_bullets $@ "$(ID)"

# Run the prompt eval against the real model. Costs money; needs ANTHROPIC_API_KEY and
# ANTHROPIC_MODEL in .env. Writes evals/results/. Never runs in CI.
# `make eval ARGS=--prompts=v2` measures the v2 tailoring prompt; the default is v1, which the app runs.
eval:
	cd backend && uv run python -m evals.run $(ARGS)

# Check that the posting is found in the messy pasted pages in evals/pages/. Costs money; needs
# ANTHROPIC_API_KEY and ANTHROPIC_MODEL in .env. Writes evals/results/. Never runs in CI.
eval-intake:
	cd backend && uv run python -m evals.run_intake

# Check that resume bullets trace to their sources, for the postings in evals/jds/. Costs money;
# needs the Anthropic and Voyage settings in .env. Writes evals/results/. Never runs in CI.
eval-facts:
	cd backend && uv run python -m evals.run_fact_check

# Check that drafts written with the sample stories state nothing their sources do not, three runs
# for each posting. Costs money; needs the Anthropic and Voyage settings in .env. Writes
# evals/results/. Never runs in CI.
eval-stories:
	cd backend && uv run python -m evals.run_stories

test:
	cd backend && uv run pytest
	cd frontend && npm test

lint:
	cd backend && uv run ruff check . && uv run ruff format --check .
	cd frontend && npm run lint
