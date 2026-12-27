# Issue #8, step by step

A log of building [issue #8](https://github.com/gorden-iliya/lesson-09-sdd/issues/8) (edit the justification before approving): what was built, why, and how it was tested.

```
review --PAUSE--> approve ------------> act (files it) --> decide --> answer
            |---> edit: new text -----> act (files the new text) --> decide --> answer
            \---> reject + reason ----------------------> decide --> answer
```

## The pieces

| Piece | What it does | Why |
|---|---|---|
| `review`, action "edit" | Puts the new text in the call and approves it | One step for the approver |
| Only the justification can change | Employee and software stay as proposed | The checks were made for that employee and that software |
| Same message ID | The edited proposal replaces the original | The conversation shows what was really filed |
| Empty text | The terminal goes back to the question; `review` refuses it | An empty justification must not be filed by accident |

## Tests

- **Unit tests (free):** 81 pass, 5 of them new, in `tests/test_approval.py`: an edit files once with the new text and replaces the message, editing one of two requests leaves the other alone, an empty edit files nothing, and the terminal question (2).
- **Real model, 4 paid runs with a fake write tool:** the new text was filed exactly once in all 4, without a second approval.
- **Real run against the server:** an empty text went back to the question, then the new text was filed as AR006, pending approval. The saved conversation holds one proposal, with the new text. AR005 was the last real request before it, so the rejected runs in between filed nothing.
- **Evals:** not repeated, because the prompts didn't change.

## "Done when" list

| Item | Checked by |
|---|---|
| The CLI offers edit and asks for the new justification | unit test, real run |
| The edited message keeps its ID and replaces the original | unit test |
| The write tool runs once, with the edited text | unit test, 4 real-model runs, real run (AR006) |

## Known problem, not caused by #8

The final answer doesn't always follow the prompt. In the 4 real-model runs, 1 said "you'll be notified", which nothing does, and 2 didn't tell the employee that their role isn't confirmed. The approver always sees that warning. Idea: let code add the fixed facts to the answer.
