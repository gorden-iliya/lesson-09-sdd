# Issue #5, step by step

A log of building [issue #5](https://github.com/gorden-iliya/lesson-09-sdd/issues/5) (file the Webex request after a person approves it): what was built, why, and how it was tested.

```
decide --wants to file--> review --PAUSE--> person approves --> act (files it) --> decide --> answer
   \---- no request needed ----> answer
```

## The pieces

| Piece | What it does | Why |
|---|---|---|
| `decide` | Gets one tool, `create_access_request`, and asks to call it | Asking isn't doing: the call waits for `review` |
| `review` | `interrupt()` stops the run and shows the request | Nothing is filed before a person approves. Each request needs its own approval |
| `act` | `ToolNode` runs the approved call over MCP | A failed call becomes a message, so the employee is told that nothing was filed |
| `InMemorySaver` + `thread_id` | Remembers where the run paused | Without it the run can't continue. #9 replaces it with a file |
| `ambiguous` | True when several employees match | The model then doesn't get the write tool at all |
| `ask_approval` | Asks in the terminal | Anything except "a" or "approve" stops the run and files nothing |

**Good to know:** after a pause, `review` runs again from its first line. So it must not call a model or change anything before `interrupt()`.

## What the real model showed

The first version passed all unit tests, but had two problems with the real model:

| Problem | First version | Fix | After |
|---|---|---|---|
| Refused to file for Webex because the role isn't confirmed | filed in 4 of 6 | Prompt: the model doesn't decide about access, a person does | 10 of 10 |
| Proposed a request for Maya Cohen without asking which Maya | 1 of 3 | Code: no write tool when several people match | 0 of 6 |

About half of the answers also promised "you'll be notified", which nothing does. The prompt now forbids it, and an eval check looks for it.

## Tests

- **Unit tests (free):** `python -m pytest -q`, 57 pass. `tests/test_approval.py` has 8 new ones: the run pauses before the write, approval files once, no pause without a request, every request needs its own approval, an unknown decision files nothing, a failed write reaches `decide`, and the tool is offered only for one person (2 cases).
- **Evals (15 paid runs):** `python evals/run_evals.py`, every check passes. The evals approve requests by themselves, so they use a **fake** write tool.
- **Real runs against the server:** saying "n" filed nothing. Then "a" filed **AR005**, the first free number, so the refused run had written nothing. The remote work question didn't pause.

## "Done when" list

| Item | Checked by |
|---|---|
| `decide` holds only `create_access_request` and follows the filing rule | unit test, evals 8/8 |
| The first run pauses with the ID, software and justification; nothing is written | unit test, real run |
| Approval writes exactly once and returns `pending_approval` | unit test, real run (AR005) |
| Then `act -> decide`, and the answer never says access was granted | unit test, evals 8/8 |
| A read-only request never pauses | unit test, evals 2/2, real run |
| "Daniel": asks which one, files nothing | 3 of 3 real-model runs on the first version; the final version was checked with "Maya" (9 of 9) |

## Left for later

- #6: rejecting with a reason. For now "no" just stops the run, and the employee gets no answer.
- #7: showing the evidence and the eligibility result to the approver.
- #9: resuming after the program is closed.
