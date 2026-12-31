# Stories in the First Draft

## Overview

The tailored resume uses the base resume plus the closest storybank stories, and the page shows which bullets each story shaped.

## Requirements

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

## Browser check

| Case | Expected |
| --- | --- |
| Stories match | The bullets list their stories |
| No stories saved | Draft from the base resume, with the reason shown |
| No Voyage key, or Voyage fails | Same, and no error page |
| Edit a bullet to add an invented number | It is flagged after saving |
| Reload, approve, download the PDF | The sources are still there, and the PDF has no ids |

## Before merging, by hand

- `make eval-stories` passes in all 12 runs
- On 3 real applications that already have a draft, save the old PDF, click Tailor again and compare. At least 2 of 3 need fewer corrections, and none has a false claim
- Time one new paste. The target is 45 seconds from paste to draft

## Out of scope

- The list of unsupported requirements (feature 22)
- Filling a gap or rewriting one line from the page, and question answers
- Adding or loading stories in the web app
- Any change to `make bullets`

## References

- `@docs/features/08-tailored-draft-spec.md`, `@docs/features/09-guardrail-spec.md`, `@docs/features/19-paste-intake-spec.md`
- `@docs/architecture.md` (Bullets from the storybank)
