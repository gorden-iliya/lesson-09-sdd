# Issue #4, step by step

A log of building [issue #4](https://github.com/gorden-iliya/lesson-09-sdd/issues/4) (answer small talk without specialists): what was built, why, and how it was tested.

```
START -> plan --> specialists -> check_role -> decide -> ...   (real questions)
          \-----> answer_directly -> END                       (small talk)
```

## The pieces

| Piece | What it does | Why |
|---|---|---|
| `answer_directly` | One model call with a short prompt | `decide` has a prompt about evidence, and small talk has none |
| No tools | It uses the plain model | Small talk can't file a request |
| The planner's prompt | Not changed | It already picked nobody for small talk, so real questions can't get worse |

## Tests

- **Unit tests (free):** 84 pass. The small-talk test now also checks the prompt and that no tool is offered. It fails with the old route.
- **Real model, 24 paid runs on a copy:** 4 small-talk messages, 3 times each, used no specialist (12 of 12). 6 real questions, 2 times each, picked every specialist they need (12 of 12), also when they start with "thanks!" or "hi". For the real questions only the picked team was checked.
- **Real runs in the project:** "thanks" got a polite reply with no worker lines, and the remote work question still used the policy specialist.
- **Evals:** not repeated, because the planner's prompt and the path for real questions didn't change.

## "Done when" list

| Item | Checked by |
|---|---|
| An empty team goes to `answer_directly` | unit test, real run |
| No worker runs for an empty plan | unit test |
| `python supervisor.py "thanks"` replies politely, with no worker trace lines | real run |
