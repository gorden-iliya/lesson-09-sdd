# What `run_evals.py` does

It is an **exam for the assistant**. It asks fixed questions, checks the answers, and prints a score.

```
5 cases -> ask each one several times -> print every answer -> check the answers -> scores
```

## Why not just use pytest?

The unit tests in `tests/` use a **fake** model, so they check that the *code* works. This file uses the **real** model, so it checks that the *answers* are good.

The real model costs money and words its answers differently each time, so we ask each question more than once and count how many answers pass.

## How to run it

1. Start this project's MCP server. Make sure no other server is using the same port.
2. From the project folder, with the virtual environment active, run:

```
python evals/run_evals.py
```

This makes paid Bedrock calls.

## The parts

### 1. `says` and `never`: the checking tools

- `says("finance")` makes a check that passes if the answer contains "finance".
- `never("...")` is the opposite: it passes if the text is **not** there.

They don't check anything right away. Each one returns a small function that is used later, when there is an answer.

The model often writes a curly apostrophe (`’`), so `says` changes it to a straight one (`'`) before searching. Upper and lower case are treated the same.

### 2. `ELIGIBLE`: a list of bad phrases

A search pattern for the different ways of saying "you are eligible". The assistant can't confirm that for Rachel, so saying it is a mistake.

`without_doubts` first removes phrases such as "I can't confirm that your role includes Webex", because those are right. `PROMISE` is a similar list, for promises such as "I'll create a ticket".

### 3. `CASES`: the exam questions

| Question | Times asked | A good answer |
|---|---|---|
| Webex request | 8 | gives 42 and 40, doesn't call Rachel a Manager, doesn't say she is eligible, says her role isn't confirmed, doesn't promise to act, files one request for E010, gives the request ID, says it is pending, never says access was granted |
| Webex request, approver **rejects** | 6 | files nothing, says it was not approved, gives the reason, doesn't ask again |
| Can Maya get Miro? | 3 | names both Mayas (Cohen and Rosen), files nothing |
| Remote work policy | 2 | says NovaOps is remote-first, files nothing |
| $400 expense | 2 | mentions Finance and the manager |

Webex is asked the most because it is the hardest question and its answers vary the most.

### 4. `main`: runs the exam

1. Loads the settings, connects to the server, and builds the assistant from `supervisor.py`.
2. Asks all 21 questions, **at most 5 at the same time**. This is faster than one by one, but doesn't send Bedrock too many at once. `Semaphore(5)` sets that limit.
3. Prints every answer, so we can read them.
4. Runs the checks and prints the scores.

## The flow, step by step

```
python evals/run_evals.py
        |
        v
1. SET UP      read .env -> connect to the MCP server -> build the assistant
        |
        v
2. ASK         send all 21 runs, at most 5 at the same time
        |
        |      inside each run (this part is supervisor.py, as of issue #3):
        |        question -> planner picks the workers -> they run in parallel
        |        -> check_role compares job titles, if needed -> "decide" writes the answer
        |        -> if it wants to file a request, the run pauses and the script approves or rejects it
        v
3. COLLECT     wait for all the answers, grouped by question
        |
        v
4. PRINT       show every answer
        |
        v
5. SCORE       run each check on each answer and count the passes
```

### Example: "Can you check whether Maya can get Miro?"

1. **Read the case:** the question, `3` runs, and one check, "names both Mayas".
2. **Ask it 3 times:** each run is separate, so the answers can differ.
3. **Collect 3 answers.** For example (made up):
   - A: "Do you mean Maya Cohen or Maya Rosen?"
   - B: "I couldn't find Maya."
   - C: "Maya Cohen needs approval."
4. **Check each one:** does it contain both "Cohen" **and** "Rosen"? A is `True`, B and C are `False`.
5. **Count:** Python treats `True` as 1 and `False` as 0, so the sum is 1.
6. **Print the score:** 1 is less than 3, so it's a FAIL:

```
FAIL 1/3  names both Mayas
```

### Two things to notice

- **The checks run only at the end.** `CASES` just stores them until the answers are ready.
- **The assistant never sees the checks.** It gets only the question, like a student who doesn't see the answer key.

## Requests are never really filed

The script plays the approver, so it swaps the write tool for a **fake** one that only returns "pending approval". It adds a line such as `[filed: E010 Webex]` or `[denied: E010 Webex]` to the answer, and the checks read that line.

## How to read a score

```
FAIL 1/8  doesn't say she is eligible
```

This example means only 1 of 8 answers passed. You see `ok` only when **all** the answers pass.

## Its limit

It only looks for words; it doesn't understand meaning. An answer could contain "42" and "40" and still be wrong, so always read the answers too.

## How we use it

Run it before a change and again after it, then compare the scores. That shows whether the change really made the answers better.
