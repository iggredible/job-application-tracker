# Sample stories: earlier roles (made up)

## Faster releases with Docker and GitHub Actions
Employer: Brightwater Labs

**Situation:** A release took 3h of manual steps and often failed late.

**Task:** Make releases routine.

**Action:** I moved deployments to Docker images built and shipped by GitHub Actions, with a smoke test before traffic switched.

**Result:** Release time dropped to 20min.

## The nightly lock on orders
Employer: Brightwater Labs

Every night the orders table locked for 9 minutes and support heard about it each morning. I traced it to a migration-style cleanup job that updated everything in one transaction. I rewrote it to work in small batches with a supporting index, and the lock went away.

## Raising test coverage on a booking app
Employer: Corvane Digital

**Situation:** The booking product broke often after small changes.

**Task:** As a junior developer, I wanted changes to be safer.

**Action:** I wrote unit tests for the booking and payment paths first, then added a coverage check to every pull request.

**Result:** Coverage rose from 31% to 74%.
