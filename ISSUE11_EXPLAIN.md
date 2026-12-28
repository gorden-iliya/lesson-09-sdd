# Issue #11, step by step

A log of building [issue #11](https://github.com/gorden-iliya/lesson-09-sdd/issues/11) (compare the team with a single agent): what was built, why, and how it was tested. The results and the conclusion are in `README.md`, under "Team or single agent?".

## The pieces

| Piece | What it does | Why |
|---|---|---|
| `CostCounter` | Counts the tokens and calls of the whole run | The planner, the title check and the final decision cost something too |
| `run_team` | Stops at the approval question | Nothing is filed, and the single agent doesn't file either |
| `run_single_agent` | One agent with exactly the specialists' tools | No write tool, so it can't file |
| `SINGLE_AGENT_PROMPT` | The specialists' main instructions in one prompt | A weak prompt would make the comparison unfair |
| One after the other | `--compare` never runs both at once | Running at the same time would distort the times |

## All measurements

5 runs per side, one at a time. Which side went first alternated.

| | Seconds | Tokens | Calls |
|---|---|---|---|
| Webex, team | 7.3, 7.4, 11.4, 6.8, 7.1 | 15,628 15,692 15,464 15,130 15,454 | 10 each |
| Webex, one agent | 6.4, 6.8, 13.0, 6.4, 6.6 | 11,026 11,141 11,033 13,205 11,026 | 5, once 6 |
| Remote work, team | 4.2, 4.3, 4.0, 4.6, 7.2 | 7,125 7,084 6,973 7,152 7,008 | 5 each |
| Remote work, one agent | 2.8, 3.0, 2.8, 2.9, 5.5 | 5,098 5,095 5,015 5,095 5,025 | 3 each |

The answers were read too. In all 5 Webex runs the single agent said or implied that the role includes Webex, for example "Customer Success Managers (your role)". The team marked the role as not confirmed in all 5.

## Tests

- **Unit tests (free):** 91 pass, 4 of them new: the single agent holds only the read tools, the team stops at the approval and files nothing, every model call is counted, and `--compare` prints both.
- **Evals:** not repeated, because the team's prompts and steps didn't change.

## "Done when" list

| Item | Checked by |
|---|---|
| The single agent holds the five read tools and no write tool | unit test |
| `--compare` never files a request | unit tests |
| Time, tokens and model calls side by side | unit test, real run |
| The README states the trade-off with measured results | `README.md` |
| The README says that the single agent doesn't do the filing step | `README.md` |

## Limits

- Only 5 runs per side and 2 questions. Times vary (one Webex run took 11 to 13 seconds on both sides).
- The PRD assumed that a single agent answers the Webex case correctly. It didn't, so decision 14 was corrected.
