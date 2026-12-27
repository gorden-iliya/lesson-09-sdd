# Fixing the final answer, step by step

The problem: after a request was handled, the model wrote the whole answer. Sometimes it left out that the role isn't confirmed (2 of 4 runs), or promised "you'll be notified" (1 of 4), which nothing does.

The fix: **code writes the facts, and the model only adds the seat numbers.**

```
Request AR007 for Webex is filed. Status: pending approval.                       <- code
I couldn't confirm that your role, Customer Success Specialist, includes Webex.   <- code

There are currently 42 active seats of Webex, and the seat limit is 40.           <- model
```

After a rejection or an error, code writes the whole answer and no model is called.

## Three tries

| Try | Result |
|---|---|
| 1. Show the model the facts and ask it to add a sentence | It repeated them and gave the seat numbers 0 of 8 times |
| 2. Hide the facts and give it one small job | All checks passed, but after one rejection it said "your manager has said there is no budget", and nobody knows that the approver is the manager |
| 3. No model call after a rejection | All checks passed, and all 14 Webex answers read correctly |

Lesson: a full score doesn't mean that the answers are right. Read them too.

## Tests

- **Unit tests (free):** 84 pass, 3 of them new.
- **Evals (21 paid runs, on a copy with the same code):** every check passed, including a new one, "gives the request ID".
- **Real runs against the server:** an approved request was filed as AR007, and a rejected one filed nothing. Both answers were correct.

## Limits

- If the title check fails completely, the employee doesn't get the role warning. The approver still does.
- Code reads `request_id` and `status` from the server's result. If the server renamed them, the answer would say "(no ID)" and assume "pending approval".
