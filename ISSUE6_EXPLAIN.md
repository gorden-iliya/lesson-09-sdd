# Issue #6, step by step

A log of building [issue #6](https://github.com/gorden-iliya/lesson-09-sdd/issues/6) (reject with a reason, and still answer the employee): what was built, why, and how it was tested.

```
review --PAUSE--> approve --> act (files it) --> decide --> answer
            \---> reject + reason -------------> decide --> answer that explains why
```

## The pieces

| Piece | What it does | Why |
|---|---|---|
| `review` | On "reject", adds a `DENIED by approver: <reason>` message for that call | Every tool call needs a result, or the next model call fails. It's also how `decide` learns the reason |
| `Send("act", allowed)` | Runs only the approved calls | With two requests, approving one must not file the other |
| `ask_approval` | Accepts only approve or reject, and asks for a reason | A typo must not approve or reject anything |
| Rule in `DECIDE_PROMPT` | Say it wasn't approved, give the reason, don't call the tool again | The employee is owed an answer |

If no reason is given, the message says "no reason given", so the model doesn't make one up.

## Tests

- **Unit tests (free):** `python -m pytest -q`, 66 pass. 9 new cases: a rejection files nothing and the employee gets an answer, a missing reason (2), only the approved one of two requests is filed (3), and the terminal question (3).
- **Evals (21 paid runs, on a copy with the same code):** every check passes. New case: the approver rejects the Webex request, 6 runs, 6/6 on every check.
- **Real run against the server:** typed "maybe" (it asked again), then "r" and a reason. The trace showed `0 approved, 1 rejected`, the employee got an answer with the reason, and the program exited normally.

**Known flaw:** the real run's answer gave the right reason (no budget), but also said that no request was filed "because the seat limit has been reached". The approver didn't say that. In the 6 eval answers this didn't happen, and no check looks for it.

## "Done when" list

| Item | Checked by |
|---|---|
| The CLI offers reject and asks for a reason | unit test, real run |
| Every pending tool call gets a `DENIED by approver` message | unit tests |
| The write tool never runs | unit test, evals 6/6 |
| The employee gets an answer with the reason, and the program exits cleanly | evals 6/6, real run |
