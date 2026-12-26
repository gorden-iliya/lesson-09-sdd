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

## Before starting #2

Add this line to `.env`:

```
MCP_SERVER_URL=http://127.0.0.1:9876/mcp
```

Issue #2 includes adding `langgraph-checkpoint-sqlite`, `pytest` and `pytest-asyncio` to `requirements.txt`. Keep `mcp<2` pinned.

## Keep in mind

- **Cost:** the unit tests are free. Checking #2, #3, #5, #7, #11, #12 and #13 for real makes paid Bedrock calls, as does any other real run.
- **Eligibility check (#7):** so far it has only been tested with evidence written by hand. Repeat the test with real worker reports.
- **Team vs. single agent (#11):** the PRD assumes that a single agent needs fewer model calls. This hasn't been measured yet.
- **Similarity search:** stays on the FAISS index in the provided server. Postgres and OpenSearch aren't used.
