# Resume PDF

## Overview

Download a tailored resume as a PDF, in the look of the user's own script, and see how many pages it has.

## Requirements

- `GET /resumes/{id}/pdf` returns the PDF of a tailored resume, as its text is saved now. An unknown id, or the base resume, is a 404. A rejected resume is a 409
- A draft can be downloaded too, because an approved resume can no longer be edited and its length has to be checked before. The file name of a draft ends in `_DRAFT`
- The PDF is made as in the user's script: Markdown to HTML, one stylesheet (`app/assets/resume.css`, copied unchanged), then headless Chrome. The two text fixes of the script are kept: a list may start right after a paragraph line, and a hyphenated word never breaks across lines
- HTML in the resume is printed as plain text, never run. The page may load nothing: no scripts, pictures or other files
- Chrome gets 20 seconds and a temporary profile. When it is missing, fails or takes too long, the API answers 503 with a message that says what to do
- The title and the file name come from the resume's first heading: `Riley_Hartwell_Resume.pdf`
- The response has the page count in `X-Page-Count`. The page shows it beside the button, and marks it when it is more than one
- The Tailored resume section has a Download PDF button for a draft and for an approved resume. It waits for unsaved edits, like Tailor again
- Chrome is found by itself on macOS and Linux. `CHROME_PATH` in `.env` names another one
- One new dependency: `markdown`, which the script already uses. Nothing is stored: no new table or column
- Tests: the HTML, the file name, the page count, the failures, the endpoint and the button. One test prints with a real Chrome and is skipped where there is none

## Out of scope

- A PDF of the base resume, other layouts, cover letters
- Shrinking a resume to fit one page
- Installing Chrome or the fonts (Open Sans and Inter)

## References

- `@docs/features/10-review-flow-spec.md`, `@docs/architecture.md`
