# Issue #9, step by step

A log of building [issue #9](https://github.com/gorden-iliya/lesson-09-sdd/issues/9) (resume a paused request after a restart): what was built, why, and how it was tested.

```
python supervisor.py                -> pauses, prints an ID such as case-20261227-070337
(close the program)
python supervisor.py --resume <ID>  -> shows the same request again -> approve or reject
```

## The pieces

| Piece | What it does | Why |
|---|---|---|
| `AsyncSqliteSaver` | Saves every step to `checkpoints.db` | The memory saver loses everything when the program closes |
| `case-<date>-<time>` | The ID of the run | A person can read it and find it again |
| `--resume` | Loads the saved run and asks the question again | The workers don't run again, so it costs only the final answer |
| `saved.interrupts` check | Refuses a run that isn't waiting | A request that was already decided can't be filed twice |

`checkpoints.db` is in `.gitignore`. It contains employee names and requests, so don't share it.

## Tests

- **Unit tests (free):** 76 pass, 5 of them new, in `tests/test_resume.py`: a paused run survives a restart, a restart between two approvals keeps the first decision, the printed ID works once, an unknown ID gives a clear message, and a question together with `--resume` is refused.
- **Real runs against the server:** the program was killed while it waited, then resumed in a new process and rejected. Resuming the same ID again and an unknown ID both gave a clear message. Nothing was filed.
- **Evals:** not repeated, because the prompts, the graph and the model calls didn't change.

## "Done when" list

| Item | Checked by |
|---|---|
| The graph uses `AsyncSqliteSaver`, writing to `checkpoints.db` | real run |
| The ID is readable and printed when the run pauses | unit test, real run |
| `--resume` shows the question again and finishes the run | unit test, real run |
| An unknown or finished ID gives a clear message | unit tests, real run |
| A test pauses, closes the saver, opens a new one and resumes | `test_a_paused_run_survives_a_restart` |

## Limits

- The ID uses the time in seconds. Two runs started in the same second would share an ID and mix.
- Ctrl+C while it waits isn't tested, only a hard kill. The request is saved before the question appears.
- Old runs stay in `checkpoints.db`. To start fresh, delete the file. That also deletes requests that are still waiting.
