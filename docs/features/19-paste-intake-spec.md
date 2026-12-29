# Paste Intake

## Overview

Paste the text of a job page, however messy, click once, and get a tailored resume draft to review. One approval covers the draft and the posting analysis behind it.

## Requirements

- `POST /applications/intake` takes `{text, posting_url?}`. Blank text, or text over 100,000 characters, is a 422
- One AI call reads the paste and returns the company, the role, the line ranges that hold the posting, the requirements and the keywords. This is `posting_analysis` version `v2`, a new module. `v1` stays for the Analyze button
- Code cuts the posting out of the paste by those line ranges, so its text stays word for word. With no usable range, the whole paste is kept
- Code checks that the company and the role appear in the paste. One that does not is treated as not found. The paste as given stays in `ai_calls.request_json`
- A missing company is saved as "Unknown company" and a missing role as "Unknown role". The API returns `needs_details`, and the detail page asks the user to fill them in
- The source is LinkedIn for a linkedin.com link and company site otherwise. The user can edit it
- The application, its first timeline event and the draft analysis are saved in one transaction. A failed call saves nothing (502), and the paste stays in the box
- No new table, column or dependency
- Tailoring may start from a draft analysis. It uses the latest approved analysis, else the newest one when it is a draft. When the newest was rejected and none is approved, tailoring is refused with a 409
- Approving a tailored resume also approves the analysis it was written from, in the same transaction, when that analysis is still a draft and none is approved. Rejecting a resume leaves the analysis as it is
- Workflow steps: with a draft analysis, step 1 is available ("Draft, approved together with the resume") and step 2 is current
- Applications page: a "Create resume from a job page" card above the list, with a paste box, an optional link and a Create resume button
- After the paste is read, the detail page opens and tailoring starts by itself, once, and only when the application has no tailored resume. Reloading the page does not start it again
- Eval: `make eval-intake` runs three made-up pastes laid out like LinkedIn, Greenhouse and Workday pages and checks company, role, kept and dropped text and keywords. `make eval ARGS=--analysis=v2` measures `v2` on the four existing fixtures
- Tests: the endpoint, the line cutting, the approval rule, the steps, the eval scoring and the page flow

## Out of scope

- Stories in the tailored resume, feedback on the page, PDF, application questions, the Chrome extension
- Fetching a page from its URL
- Detecting that the same job was pasted before

## References

- `@docs/features/06-posting-analysis-spec.md`, `@docs/features/08-tailored-draft-spec.md`, `@docs/features/10-review-flow-spec.md`
- `@docs/architecture.md` (State and guards)
