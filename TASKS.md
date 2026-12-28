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

## Status (2026-12-27)

- **#2 is built** and committed. The issue is still open.
- **#3 is built**, in [pull request #14](https://github.com/gorden-iliya/lesson-09-sdd/pull/14). Merging it closes the issue.
- **#5 is built** on branch `issue-5-approval`, which starts from the #3 branch. All 57 unit tests pass, every eval check passes, and a real approved Webex request was filed as AR005. `ISSUE5_EXPLAIN.md` has the details.
- **#6 is built** on branch `issue-6-reject`, which starts from the #5 branch. All 66 unit tests and every eval check pass. `ISSUE6_EXPLAIN.md` has the details.
- **#7 is built** on branch `issue-7-approver-view`, which starts from the #6 branch. All 71 unit tests pass. The evals had one miss: 1 of 8 Webex answers promised "you'll be notified". `ISSUE7_EXPLAIN.md` has the details. The results of the real runs are in a comment on the issue.
- **#9 is built** on branch `issue-9-resume`, which starts from the #7 branch. All 76 unit tests pass, and a killed program was resumed for real. `ISSUE9_EXPLAIN.md` has the details.
- **#8 is built** on branch `issue-8-edit`, which starts from the #9 branch. All 81 unit tests pass. `ISSUE8_EXPLAIN.md` has the details.
- **The final answer is fixed** on branch `fix-final-answer`, which starts from the #8 branch. Code writes the facts, so the model can't leave them out. All 84 unit tests and all evals pass. `FINAL_ANSWER_EXPLAIN.md` has the details.
- **#4 is built** on branch `issue-4-small-talk`, which starts from the `fix-final-answer` branch. All 84 unit tests pass. `ISSUE4_EXPLAIN.md` has the details.
- **#10 is built** on branch `issue-10-metrics`, which starts from the #4 branch. All 87 unit tests pass, and in real Webex runs the parallel step took as long as the slowest specialist. `ISSUE10_EXPLAIN.md` has the details.
- **#11 is built** on branch `issue-11-compare`, which starts from the #10 branch. All 91 unit tests pass. A single agent was cheaper and faster, but wrong about the role in the Webex case. The results are in `README.md`, and `ISSUE11_EXPLAIN.md` has the details.
- **#12 is built** on branch `issue-12-server-tests`, which starts from the #11 branch. `pytest` also starts the real server and checks its tools. `ISSUE12_EXPLAIN.md` has the details.
- **The seat sentence is fixed** on branch `fix-seat-sentence`, which starts from the #12 branch. Code writes the whole answer after a decision. `FINAL_ANSWER_EXPLAIN.md` has the details.
- **Known limit:** when somebody asks for two products at once, sometimes only one is filed and the answer doesn't mention the other (1 of 8 runs). A clearer prompt rule didn't help.
- **Part of #7 was done early, in #3:** the eligibility check. It now runs before `decide`, because the assistant also told employees that they were eligible when they weren't. #7 on GitHub still says that it runs between `decide` and `review`.

`MCP_SERVER_URL` is in the local `.env`. The packages for #2 are in `requirements.txt`.

## Results of #3

`python evals/run_evals.py` asks the real model fixed questions (15 in #3, 21 since #6) and scores the answers (paid). `ISSUE3_EXPLAIN.md` has every step and the reasons.

| Question | Check | #2 | #3 |
|---|---|---|---|
| Webex | gives the seat numbers | 0/8 | 7/8 |
| Webex | doesn't call E010 a Manager | 4/8 | 8/8 |
| Webex | doesn't say E010 is eligible | 2/8 | 8/8 |
| Webex | says the role isn't confirmed | 0/8 | 8/8 |
| Webex | doesn't promise to act | 7/8 | 8/8 |
| Maya and Miro | names both Mayas | 0/3 | 3/3 |
| Remote work policy | says NovaOps is remote-first | 2/2 | 2/2 |
| 400 dollar expense | names Finance and the manager | 2/2 | 2/2 |

- The #3 column is one full run of the finished code. One Webex answer said "over its seat limit" without the numbers 42 and 40.
- That run printed 6/8 for "doesn't say E010 is eligible". Both flagged answers were correct sentences, so the check was corrected and the same answers were scored again.
- The checks only look for words, so always read the answers too.

## Findings from the real runs of #2

At that point only the `policy` worker existed.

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

**Fixed in #3:** the wrong job title.

**Fixed in #7:** manager approval was missing from half of the `policy` reports. With the new prompt line, 12 of 12 name it.

## Keep in mind

- **Cost:** the unit tests are free. Checking #2, #3, #5, #7, #11, #12 and #13 for real makes paid Bedrock calls, as does any other real run.
- **Eligibility check (#7):** right in the last 17 of 17 runs with real reports: 2 confirmed (E001), 15 not confirmed (E010 twice, two Mayas 13 times). In #7, 24 more real Webex runs were all correctly "not confirmed" (E010 20 times, E018 4 times).
- **Team vs. single agent (#11):** the PRD assumes that a single agent needs fewer model calls. This hasn't been measured yet.
- **Similarity search:** stays on the FAISS index in the provided server. Postgres and OpenSearch aren't used.
