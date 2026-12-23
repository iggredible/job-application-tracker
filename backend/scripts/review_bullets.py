"""Approve or reject a draft of resume bullets.

make approve ID=1
make reject ID=1
"""

import argparse
import sys

from app.core.db import get_session_factory
from app.models import ReviewStatus
from app.repositories.story_bullet_drafts import StoryBulletDraftRepository
from app.services.review import NotReviewable
from app.services.story_bullets import DraftNotFound, StoryBulletReviewService

DECISIONS = {"approve": ReviewStatus.APPROVED, "reject": ReviewStatus.REJECTED}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.review_bullets", description=(__doc__ or "").split("\n")[0]
    )
    parser.add_argument("decision", choices=DECISIONS)
    parser.add_argument("draft_id", type=int)
    args = parser.parse_args(argv)
    try:
        with get_session_factory()() as session:
            service = StoryBulletReviewService(StoryBulletDraftRepository(session))
            draft = service.decide(args.draft_id, DECISIONS[args.decision])
            print(f"Draft {draft.id} is {draft.status.value}.")
    except DraftNotFound:
        print(f"No draft {args.draft_id}.", file=sys.stderr)
        return 1
    except NotReviewable as error:
        print(f"Draft {args.draft_id} was not changed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
