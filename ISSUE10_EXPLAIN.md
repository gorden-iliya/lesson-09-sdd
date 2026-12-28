# Issue #10, step by step

A log of building [issue #10](https://github.com/gorden-iliya/lesson-09-sdd/issues/10) (time and tokens per specialist): what was built, why, and how it was tested.

```
Specialist      time    tokens
records         2.4s     2,773
knowledge       3.9s     3,206
policy          4.5s     4,747
Parallel step: 4.5s (slowest: 4.5s, one after another: 10.9s)
Specialists' tokens: 10,726
```

The parallel step takes as long as the slowest specialist, not the sum, so they really run at the same time. "One after another" is the times added up, not a separate run.

## The pieces

| Piece | What it does | Why |
|---|---|---|
| `worker` | Saves its own seconds and tokens in the finding | Each specialist is measured separately |
| `get_usage_metadata_callback` | Counts the tokens of every model call | It also counts a specialist that fails halfway and returns no messages |
| `plan` starts the clock, `check_role` stops it | The time of the parallel step | `check_role` starts only after every specialist has reported, and before the approver is asked |
| `format_metrics` | Prints the table at the end | Not for small talk, or for a run paused before times were saved |

## Tests

- **Unit tests (free):** 87 pass, 3 of them new: time and tokens per specialist, a failed specialist still counts, and the text of the summary.
- **Real Webex runs on a copy, one at a time:**

| Run | Parallel step | Slowest | One after another |
|---|---|---|---|
| 1 | 4.5s | 4.5s | 10.9s |
| 2 | 4.7s | 4.7s | 11.6s |
| 3 | 5.2s | 5.2s | 13.1s |

- A request resumed in a new program still showed its times (4.3s), without the time it waited. "thanks" showed no table. A request paused by the older version could still be resumed.
- **Evals:** not repeated, because the prompts and the model calls didn't change.

## "Done when" list

| Item | Checked by |
|---|---|
| Each finding carries its time and tokens | unit test |
| The summary shows each worker, slowest vs. sum, the parallel step and the total tokens | unit test, real runs |
| Waiting for the approver isn't counted | real run, resumed later |
| On a real Webex run, the wall time is close to the slowest worker | real runs |

## Limits

- Two runs took 23 and 30 seconds while several programs ran at once. The cause isn't known. Measure one run at a time.
- The total counts only the specialists, not the planner, the title check or the final answer. #11 needs the full cost.
