# Sample stories: Lumenfield Systems (made up)

## Cutting API latency with a cache
Employer: Lumenfield Systems

**Situation:** The payments API had a p95 latency of 480ms and customers were timing out.

**Task:** I was asked to bring it down without rewriting the service.

**Action:** I profiled the slow endpoints, put Redis caching in front of PostgreSQL and added cache invalidation on every write.

**Result:** p95 latency fell from 480ms to 190ms.

## Trimming the cloud bill
Employer: Lumenfield Systems

Our AWS spend kept creeping up and nobody owned it. I listed every instance with its real usage, right-sized the large ones and removed the idle ones. Over two months the monthly bill fell by 30%.

## Mentoring through design review
Employer: Lumenfield Systems

I ran the weekly design review for the payments team. Newer engineers were quiet in it, so I asked each author to send a one-page note first and paired with first-timers on theirs. All four engineers I mentored went on to lead a review of their own.
