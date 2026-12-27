# Issue #7, step by step

A log of building [issue #7](https://github.com/gorden-iliya/lesson-09-sdd/issues/7) (show the approver the full picture, with an eligibility check): what was built, why, and how it was tested.

## The pieces

| Piece | What it does | Why |
|---|---|---|
| `review` | Adds the eligibility result and the workers' reports to the pause | The approver shouldn't have to look anything up. It was all collected before the pause, so it costs no extra model call |
| No result from the check | Counts as "not confirmed" | A missing check must never look like a confirmed role |
| `format_proposal` | Shows employee, software, eligibility, records, policy and justification | Easy to read, and easy to test without typing |
| `policy` prompt | Also says who approves ordinary access | Only 1 of the first 4 reports that were read said it |

The check itself (`check_role`) was built in #3. It runs **before** `decide`, not between `decide` and `review` as the issue says, so that the answer to the employee uses the same result. It is still a separate node, so resuming doesn't repeat its model call.

## Tests

- **Unit tests (free):** 71 pass, 5 of them new.
- **Real Webex runs with real reports (24 paid, paused only, nothing approved):** E010 20 times and E018 (Customer Success Director) 4 times. Every run paused, and every one was correctly "not confirmed". The last 12 used the final prompt, and all 12 policy reports named the manager's approval.
- **Evals (21 paid runs, on a copy with the same code):** one real miss. A Webex answer said "You'll be notified once the request is reviewed", which nothing does. Another flagged answer was fine ("contact your manager"), so that check was corrected.
- **Real run against the server:** the approver saw all six lines, with "NOT CONFIRMED" and 42 of 40 seats. The request was rejected, the employee got the exact reason, nothing was filed, and the program exited normally.

## "Done when" list

| Item | Checked by |
|---|---|
| The pause holds the request, the evidence and the eligibility result | unit test, 24 real runs |
| `check_role` is a separate node, and resuming doesn't repeat it | unit test. It runs before `decide`, see above |
| The model only copies titles; code compares them, and they must appear in the reports | unit tests from #3 |
| A similar title, a missing report or a failed check shows "not confirmed" and never blocks filing | unit tests, 24 real runs |
| An exact title, singular or plural, is confirmed | unit tests |
| The CLI shows employee, role, software, seats, policy and justification | unit test, real run |
| At least 10 real Webex runs, with the results written in the issue | 20 real runs for E010, results posted as a comment on the issue |

## Good to know

- "Confirmed" never appears in a real approval with this data: the policy names only Customer Success Managers, and the only one (E001) hasn't started yet, so nothing is filed for that person.
- The policy text is written by the model and can be wrong. One report said that Managers "includes your role E018". The Eligibility line comes from code, so trust that one first.
