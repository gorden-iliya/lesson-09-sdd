# Tasks: NovaOps supervisor

The work from [`PRD.md`](PRD.md), split into 12 GitHub issues. Each one can be run and checked by itself. The PRD is also posted as [issue #1](https://github.com/gorden-iliya/lesson-09-sdd/issues/1); `PRD.md` is the main version.

GitHub has the current status and the "done when" checklist for each issue.

## Issues

| Issue | Task | Blocked by | User stories |
|---|---|---|---|
| [#2](https://github.com/gorden-iliya/lesson-09-sdd/issues/2) | Answer a policy question from start to finish: setup, config checks, server connection, one worker, CLI | None | 4, 8, 9, 14, 15, 23 |
| [#3](https://github.com/gorden-iliya/lesson-09-sdd/issues/3) | Pick a team and run it in parallel | #2 | 6, 10, 13, 17, 18, 19 |
| [#4](https://github.com/gorden-iliya/lesson-09-sdd/issues/4) | Reply to small talk without running a team | #3 | 5 |
| [#5](https://github.com/gorden-iliya/lesson-09-sdd/issues/5) | File the Webex request after approval | #3 | 1, 2, 7, 9, 20, 21, 24, 25, 30 |
| [#6](https://github.com/gorden-iliya/lesson-09-sdd/issues/6) | Reject with a reason, and still answer the employee | #5 | 3, 22, 28 |
| [#7](https://github.com/gorden-iliya/lesson-09-sdd/issues/7) | Show the approver the full picture, with an eligibility check | #5 | 26 |
| [#8](https://github.com/gorden-iliya/lesson-09-sdd/issues/8) | Edit the justification before approving | #5 | 27 |
| [#9](https://github.com/gorden-iliya/lesson-09-sdd/issues/9) | Resume a paused request after a restart | #5 | 16, 29 |
| [#10](https://github.com/gorden-iliya/lesson-09-sdd/issues/10) | Show time and tokens per worker | #3 | 11 |
| [#11](https://github.com/gorden-iliya/lesson-09-sdd/issues/11) | Compare the team with a single agent | #10 | 12 |
| [#12](https://github.com/gorden-iliya/lesson-09-sdd/issues/12) | Test against the real MCP server | #2 | 23 |
| [#13](https://github.com/gorden-iliya/lesson-09-sdd/issues/13) | Final acceptance: manual runs and `validate-lab` | #4, #6-9, #11, #12 | Checks all 30 |

An agent can finish #2-#12 alone. **#13 needs a person.**

## Order

```
#2 ─┬─ #3 ─┬─ #4 ─────────────────────┐
    │      ├─ #5 ─┬─ #6, #7, #8, #9 ──┼─ #13
    │      └─ #10 ─── #11 ────────────┤
    └─ #12 ───────────────────────────┘
```

#6-#9 don't depend on each other, but they all change `supervisor.py`. Do them one at a time to avoid merge conflicts.

## Status (2026-12-26)

**#2 is built and works against the real server. The issue is still open.** All 26 unit tests pass, with and without a `.env`. `MCP_SERVER_URL` is in the local `.env`, and the three missing packages are in `requirements.txt`.

## Findings from the real runs of #2

Only the `policy` worker exists so far, so the Webex case isn't expected to be fully right yet.

**Works**
- The remote work question gets a correct answer, in about 8-9 seconds.
- A question that no policy covers (the cafeteria menu) gets a plain "I don't have that".
- With the server stopped, the program exits with a clear message.
- After a prompt change, the `policy` worker stopped giving advice (6 of 6 Webex runs).

**Webex results, 8 runs before and 8 runs after the second round of prompt changes**

| Check | Before | After |
|---|---|---|
| The `policy` report names the job titles for Webex (Customer Success Managers) | 0 of 8 | 8 of 8 |
| It says that standard access needs manager approval | 1 of 8 | 4 of 8 |
| The answer states "no seats available" as fact, with no seat data | 1 of 8 | 0 of 8 |
| The answer says that a request already exists or is queued | Several | 0 of 8 |
| **New:** the answer tells E010 that they are a Customer Success *Manager* (they are a *Specialist*) | 0 of 8 | **3 of 8** |

The changes: the `policy` worker also reads the access management and onboarding policies for software requests, all in one turn, and `decide` has rules against unconfirmed causes and requests that don't exist. `PRD.md` matches.

**Still open**
1. **Wrong job title (#3):** the `policy` worker doesn't know the employee's job, but sometimes writes "your role should have it". Tell it never to say which role the employee has, and tell `decide` to take the job title only from the `records` report. Then check that the answer says "Specialist".
2. **Manager approval (#3, #7):** still missing from half of the reports.

If either one stays unreliable, have the worker return a JSON schema with required fields for job titles and approvals.

## Keep in mind

- **Cost:** the unit tests are free. Checking #2, #3, #5, #7, #11, #12 and #13 for real makes paid Bedrock calls, as does any other real run.
- **Eligibility check (#7):** it was right in 40 of 40 runs, but only with evidence written by hand that included the job titles. Real reports now include them too, so repeat the test with real reports.
- **Team vs. single agent (#11):** the PRD assumes that a single agent needs fewer model calls. This hasn't been measured yet.
- **Similarity search:** stays on the FAISS index in the provided server. Postgres and OpenSearch aren't used.
