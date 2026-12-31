# Requirement Gaps

## Overview

Beside the draft, list each must-have requirement that neither the base resume nor a story supports.

## Requirements

- New prompt `requirement_gaps` v1 gets the numbered must-have requirements, the base resume and the stories given to the draft. It returns the numbers of those with no support
- Code turns the numbers back into the posting's own wording and drops a number that was not given
- The call runs at the same time as the draft call. With no must-have requirement, no call is made
- A failed gap call still saves the draft, and the page says the gaps could not be checked. A failed draft call saves nothing
- One migration adds one JSONB column to `resumes` for the result. The list is made once per draft and does not change with edits
- The Tailored resume section shows the list under "Nothing of yours shows this". With no gaps, it says that every must-have is supported. Drafts saved before this feature show nothing
- `make eval-stories` also checks that the Kubernetes platform posting lists Kubernetes as a gap, and that no requirement the resume or a story clearly supports is listed
- Tests: the numbers, both kinds of failure, an old draft, and the page
- No new dependency

## Browser check

- Gaps are shown, are still there after a reload, and a failed gap call shows the draft with its message

## Out of scope

- Filling a gap from the page

## References

- `@docs/features/21-stories-in-draft-spec.md`, `@docs/features/06-posting-analysis-spec.md`
