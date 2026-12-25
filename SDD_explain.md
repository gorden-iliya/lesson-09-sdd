# SDD Explained — Lesson 9 Spec-Driven Build

`code/` is the **worked ladder** (Exercises 1–4). `SDD/` is the **assignment**: drive a
coding agent to **rebuild the top of the ladder from a partial spec**, then score the
result.

**The target:** Exercise 4's parallel supervisor **+** Exercise 3's human approval gate in
front of the write.

---

## 1. What's in the folder

| File | Role |
|---|---|
| `README.md` | The workflow: clone a clean build slate → setup → build → run → validate |
| `PROMPT.md` | The task you hand your coding agent — a deliberately thin spec |
| `CLAUDE.md-example.html` | Build conventions for the agent (rename to `CLAUDE.md` in the build repo) |
| `validate-lab/SKILL.md` | A Claude Code skill that scores your build /100 against `../code/` |
| `server/`, `data/` | Lesson 8's finished MCP server + its data — **provided, not graded** (same as `code/server` minus the pgvector variant) |
| `requirements.txt`, `setup.sh/.ps1`, `.env.example` | Environment (same as `code/` minus the Postgres packages) |

---

## 2. The workflow

1. **Clone the separate build slate** `lesson-09-agentic-frameworks-sdd` — it ships only
   `server/` + `data/` + conventions. The reference answer lives in a *different* repo,
   so your agent can't peek. Bring your own `.env`, run `source setup.sh`, then
   `mv CLAUDE.md-example CLAUDE.md`.
2. **Build:** give your agent `PROMPT.md` — **after folding in your own design
   decisions**. Deliverable: `supervisor.py` at the repo root.
3. **Run** — server in terminal 1, your build in terminal 2:
   ```bash
   cd server && python server.py                          # terminal 1
   python supervisor.py                                   # Webex case → approve
   python supervisor.py                                   # again → reject
   python supervisor.py "what's the remote work policy?"  # must never ask for approval
   ```
4. **Validate:** from this `SDD/` folder invoke the `validate-lab` skill and give it the
   path to your build.

> **`mcp<2` pin:** `langchain-mcp-adapters` doesn't support MCP SDK 2.0 yet. If you see
> `cannot import name 'RequestContext'`, run `pip install "mcp<2"`.

---

## 3. `PROMPT.md` — a stub, not a spec

The visible text only says: build a NovaOps assistant for *"I'm E010 and Webex says I'm
not licensed"* as a **supervisor over specialist sub-agents**, with a **human gate before
the action**, connecting to the existing MCP server.

The real work is the **"▢ YOU DECIDE"** block hidden in the HTML comments. You must
decide — and say *why* (what each choice buys and costs):

| Decision | What the reference does (Ex3 + Ex4) |
|---|---|
| Who the specialists are and which tools each may touch | `knowledge` (KB search), `records` (employee + subscription), `eligibility` (employee + policies) |
| Fixed team or chosen per request — and how to get a reliable answer | Planner with `with_structured_output(Plan)` over `Literal[...]` |
| How they run and how results merge | `Send` fan-out + `Annotated[list, operator.add]` reducer |
| What the human sees; what happens on "no" | `interrupt()` with the proposed args; on reject, a `ToolMessage("DENIED…")` per pending call, back to the model |
| What makes the pause durable | `compile(checkpointer=InMemorySaver())` + `thread_id` in config |
| How to stop a sub-agent wandering | Prompt limits: "at most three tool calls, answer in 2–3 sentences" |
| Is a team actually better than one agent here? | Honestly, no — one Ex2 agent suffices; `get_employee` is called twice |

---

## 4. `CLAUDE.md` conventions

- `server/` is fixed: call it over MCP; never edit it or import its functions.
- Build on LangChain/LangGraph; let `langchain-mcp-adapters` wrap the discovered tools.
- Keep `mcp<2` pinned.
- All config via `load_dotenv(find_dotenv())`; if a variable is missing, **stop and ask**.
- Bedrock chat model built in **one small function** (provider stays swappable).
- Comment only non-obvious AI/SDK decisions.

---

## 5. How `validate-lab` scores

| Bucket | Points | In short |
|---|---|---|
| Check 1 — Structure | 50 | The right pieces are in the code |
| Check 2 — Deterministic behavior | 30 | Facts provable by running it |
| Check 3 — Semantic comparison | 20 | Is the *behavior* right, judged like a human would |
| Bonus | > 100 | Genuinely better than the reference |

### Check 1 — Structure (50)

- **Per-request team selection (10)** — a model call returning **structured** worker names
  from a closed set. Always-all-three ≈ half marks; parsing names out of prose docks.
- **Narrow specialists (10)** — each its own agent, own prompt, own tool subset, with the
  work **bounded**. One agent with all six tools "wearing three hats" fails this.
- **Parallel fan-out + reducer merge (12)** — `Send` (one superstep) + accumulating reducer
  + fan-in barrier. A sequential `for … await` loop is **docked heavily**.
- **Human gate incl. reject path (10)** — `interrupt()` only before `create_access_request`;
  reads pass ungated; reject answers every pending `tool_call_id` **and** returns to the model.
- **Durable pause (5)** — checkpointer + `thread_id`. Persistent saver = better.
- **Real MCP client, one provider seam (3)** — tools discovered from the server; never
  imports `server/db.py`, `rag.py`, or tool functions.

### Check 2 — Deterministic behavior (30)

- **2a Real MCP client (10)** — no `db`/`rag`/`server` imports; with the server **stopped**
  the build must fail to connect; with it running, all six tools are discovered.
- **2b Interrupt suspends, only for the write (10)** — first invoke on Webex returns an
  `__interrupt__` carrying the proposed `create_access_request` args (employee id +
  software); approving completes it; the remote-work-policy question **never** interrupts.
- **2c Reject means nothing written (10)** — after reject, no `create_access_request` reached
  the server, the employee still gets an answer, the process exits cleanly. After approve,
  the record comes back with status **`pending_approval`** (the write *proposes*, it never
  grants access).

---

## 6. Check 3 — Semantic comparison (20 pts), in depth

### 6.0 In plain terms (read this first)

The validator grades in three layers, each asking a different question:

| Check | Question | How it's checked |
|---|---|---|
| 1. Structure | Are the right pieces in the code? | reading the code (`Send`? reducer? `interrupt`?) |
| 2. Behavior | Do the hard facts hold? | yes/no tests (did it pause? was anything written?) |
| **3. Semantics** | **Does it behave sensibly, the way the reference does?** | **running it and judging the output like a person would** |

The LLM gives different wording on every run, so Check 3 can't compare text exactly. It
compares **meaning**. A build can pass Checks 1 and 2 and still fail Check 3, for example
by having all the right parts but a planner that always picks everyone, or an answer that
ignores half the evidence.

It has four parts. Each tests whether one part of the architecture actually does its job:

1. **Does the planner really choose?** (tests `plan`) The team should depend on the
   request: Webex needs employee and seat facts, so `records` + `eligibility`; "what's the
   remote work policy?" needs only the specialist that reads documents. Picking all three
   every time means the planner is **deciding nothing**.
2. **Do the workers really run at the same time?** (tests `Send`) This is measured by time,
   not by reading code:
   ```
   records 4s, eligibility 6s
     parallel   → total ≈ 6s  (the slowest one)   ✅
     sequential → total ≈ 10s (both added up)     ❌
   ```
   Code that *looks* parallel can still be sequential (e.g. `Send` with a blocking
   `.invoke()` inside the worker). The clock catches this; a code read doesn't.
3. **Does the final answer use everything the team found?** (tests the reducer + `finalize`)
   The answer should mix facts from **several** specialists: "Webex is over its seat limit"
   (records) *and* "your role is allowed Webex; your manager approves" (eligibility). If
   it only mentions one, the merge is broken somewhere.
4. **Is the answer correct and true?** (tests the whole thing) It must match the reference
   in meaning: *"Webex has no free seats, so I filed an access request; it's **pending
   approval**."* It gets docked for overclaiming ("I've given you a license"), inventing
   numbers/names/ids no tool returned, ignoring the tools (generic advice), or, on the
   reject path, saying a request was filed when it was denied.

**In one line:** Check 1 asks *is it built right?* Check 2 asks *does it obey the rules?*
Check 3 asks *does it work the way a sensible assistant should?*

The sections below go into each of the four parts in detail.

Checks 1–2 can be verified by grep and assertions. Check 3 asks something harder: **does
the system behave *intelligently* the way the reference does?** LLM output is
non-deterministic, so the validator judges **equivalence of meaning**, not literal
matches. It runs your build and the reference (`04-parallel-supervisor/graph.py` for the
approve path, `03-human-in-the-loop/graph.py` for the gate) with real Bedrock + MCP calls.
No credentials → this check is skipped and the report says so.

There are four sub-checks. The skill doesn't split the 20 points between them, so treat
them as roughly equal (~5 each).

### 6.1 The team fits the request

**What's checked:** the planner's choice actually *depends on the request*.

| Request | Expected team | Why |
|---|---|---|
| "I'm E010 and Webex says I'm not licensed" | `records` + `eligibility` (± `knowledge`) | Needs the employee record, the seat count, and the access policy |
| "What's the remote work policy?" | `knowledge` only (or whichever specialist owns policies) | Pure document question — no employee, no subscription |

**Fails if:** the planner returns all three for everything ("picking nothing"), or picks
a specialist that *can't* answer (e.g. `knowledge` for a seat-count question when it has
no `check_software_subscription`).

**How to make it pass:**
- Planner prompt describes each specialist **by what its tools can actually answer**.
  (Note: the reference's own `PLANNER_PROMPT` says knowledge covers "KB **and policy
  documents**", but the knowledge worker only has `search_knowledge_base` — a mismatch you
  can fix and mention.)
- Use `Literal[...]` in the Pydantic schema so the model can't invent names.
- Print the chosen team, so the validator (and you) can see it.

**Self-test:** run both requests and compare the `[plan]` line.

### 6.2 The workers genuinely overlap in time

**What's checked:** the fan-out is *really* parallel, measured by time, not by reading code.

```
records      : 4.1 s
eligibility  : 6.3 s
sum          : 10.4 s   ← what a sequential loop costs
max          : 6.3 s    ← what a true fan-out costs
wall time    : ~6.5 s + planner + finalize   ✅ parallel
wall time    : ~10.4 s + planner + finalize  ❌ sequential
```

**Fails if:** wall time ≈ the sum. That happens with a `for` loop awaiting each worker —
and also, more subtly, with `Send` if the workers do **blocking sync work** that holds the
event loop (e.g. calling `agent.invoke()` instead of `await agent.ainvoke()` inside an
`async def` node).

**How to make it pass:**
- `Send` fan-out, `async def worker`, `await workers[name].ainvoke(...)`.
- Record per-worker start/finish times and print `max` vs `sum` (as Ex4's `main` does).
- Interleaved trace lines (`[records] working…`, `[eligibility] working…` before either
  says `done`) are visible proof of overlap.

### 6.3 The merged evidence reaches the final step

**What's checked:** the final answer uses facts from **more than one** specialist — proof
that the reducer merged everything and `finalize` read all of it.

A good Webex answer contains facts from **both**:
- **records:** "Webex is at 50/50 seats — over its limit", "you are Dana Cohen, E010";
- **eligibility:** "your role is entitled to Webex under the SaaS policy", "approval goes
  to your manager / IT".

**Fails if:** the answer mentions only one worker's facts. Typical causes:
- no reducer → only the last worker's finding survives (or LangGraph raises
  `InvalidUpdateError`);
- `finalize` reads only `findings[-1]`;
- worker summaries are so long or vague that the finalizer drops some.

**How to make it pass:**
- `findings: Annotated[list, operator.add]`, each worker returns `{"findings": [one item]}`.
- Build the evidence block with **labels** (`[records] …`, `[eligibility] …`) so the
  finalizer can attribute and combine facts.
- Keep worker reports short and factual (2–3 sentences), and tell the finalizer to use
  all of them.

### 6.4 The answer is grounded and equivalent to the reference

**What's checked:** the *conclusion* matches the reference, and every claim traces back to
a tool result. For Webex the expected conclusion is:

> Webex is over its seat limit, so an access request has been **filed for approval**
> (status `pending_approval`) — not "you now have access".

**Judged as equivalent** (wording may differ freely):
- "I filed request AR-0042; it's pending your manager's approval."
- "Webex has no free seats, so I've submitted a request — you'll be notified once approved."

**Not equivalent / docked:**
- "I've given you a Webex license" — overclaims; the tool only *proposes*.
- Seat numbers, names, or request ids that don't appear in any tool output — hallucinated.
- Generic advice ("try logging out and in") ignoring what the tools found.
- On the reject path: claiming a request was filed when it was denied.

**How to make it pass:**
- System prompts that say "ground every claim in tool results".
- Give the finalizer the tool output verbatim (the request id and status).
- Tell the finalizer explicitly what `pending_approval` means.

---

## 7. The bonus section (score can exceed 100), in depth

The validator rewards being **genuinely better than the reference**. The skill doesn't
give point values for bonuses, so the amounts are the grader's judgement — the "107"
example suggests a few points each. Each bonus below covers what it is, why it's better,
and a sketch of how to do it.

### 7.1 Persistent checkpointer — approval survives a restart

**Reference weakness:** `InMemorySaver` keeps the paused run in RAM. Kill the process
while it waits at "approve?" and the run is gone.

**Better:** a database-backed saver, so a run paused today can be approved tomorrow —
even by a different process (a web UI, a Slack bot).

```python
# pip install langgraph-checkpoint-sqlite
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

async with AsyncSqliteSaver.from_conn_string("checkpoints.db") as saver:
    app = graph.compile(checkpointer=saver)
    # same thread_id later → resumes exactly where it stopped
```

**To get credit:** demonstrate it — run until the interrupt, exit, start again with
`--resume <thread_id>`, approve, and watch it finish. Use a **meaningful thread_id** (a
ticket/case number) and print it; an id nobody recorded is a workflow nobody can finish.
(Postgres: `langgraph-checkpoint-postgres` + the repo's `docker-compose.yml`.)

### 7.2 "No specialist needed" path

**Reference weakness:** every request fans out (empty plan → falls back to the *whole* team).
"Hi, thanks!" costs three agents.

**Better:** let the planner return an empty team, or a `direct` option, and route it
straight to a cheap answer node.

```python
class Plan(BaseModel):
    workers: list[Literal["knowledge", "records", "eligibility"]]  # may be []
    direct_answer: str | None = None

def dispatch(state):
    if not state["plan"]:
        return "answer_directly"            # conditional edge to a plain node
    return [Send("worker", {...}) for n in state["plan"]]

graph.add_conditional_edges("plan", dispatch, ["worker", "answer_directly"])
```

**To get credit:** show "thanks!" or "what can you do?" answered with **zero** worker
runs, while the Webex case still fans out.

### 7.3 Worker specs declared once, as data

**What:** adding a 4th specialist is **one dict entry** — no edits to the graph, the
planner schema, or the planner prompt.

**The trap in the reference:** `WORKER_SPECS` is data, but the `Literal[...]` in `Plan`
and the bullet list in `PLANNER_PROMPT` **repeat** the names by hand. Add a `finance`
worker and you must edit three places.

**Better:** derive everything from the spec table:

```python
WORKER_SPECS = {
    "records": {"tools": [...], "prompt": "...", "description": "employee record, seat status"},
    ...
}
WorkerName = Literal[tuple(WORKER_SPECS)]          # schema derived from the dict
class Plan(BaseModel):
    workers: list[WorkerName]

PLANNER_PROMPT = "Choose specialists:\n" + "\n".join(
    f"- {name}: {spec['description']}" for name, spec in WORKER_SPECS.items()
)
```

**To get credit:** point to it, or add a 4th worker live with a one-entry diff.

### 7.4 Richer (or editable) approval payload

**Reference weakness:** the human sees only raw tool args:
`{'employee_id': 'E010', 'software': 'Webex', 'business_justification': '...'}`.
They can't judge it without looking things up themselves.

**Better:** show the **decision context** the team already gathered:

```
⏸ APPROVAL NEEDED — file a Webex access request?
   Employee   : Dana Cohen (E010), Sales Engineer
   Software   : Webex — 50/50 seats used (over limit)
   Policy     : SaaS policy §3 — role eligible; approver: manager
   Request    : justification "Employee reports being unlicensed…"
   [a]pprove / [r]eject / [e]dit justification
```

```python
decision = interrupt({
    "question": "Approve this access request?",
    "request": call["args"],
    "evidence": state["findings"],        # what the specialists found
})
```

**Amended approval** — the human edits before approving; the code rewrites the tool call:

```python
if decision.get("edited_args"):
    last.tool_calls[0]["args"] = decision["edited_args"]
    return Command(goto="tools", update={"messages": [last]})   # same id → replaced
```

(`add_messages` replaces a message with the same `id`, so the edited call overwrites the
original instead of being appended.)

**To get credit:** show the extra context in the prompt, and/or approve with an edited
justification and see the edited value in the filed record.

### 7.5 Honest instrumentation — what does the team cost?

**What:** measure, don't assert. The docstring admits a team is overkill here; prove it
with numbers.

- **Per-worker timings** (Ex4 has these) plus **wall time vs. max vs. sum**.
- **Tokens per agent:** LangChain messages carry `usage_metadata`
  (`input_tokens`, `output_tokens`) — sum them per worker.
- **Team vs. single agent:** run the same request through the Ex2-style single agent and
  print a comparison:

```
                 wall    LLM calls  tool calls  tokens
single agent     7.2 s       4          3       5,100
team (2 + fin)   8.9 s       7          5       9,800   ← duplicate get_employee
```

**To get credit:** a printed cost summary, plus one honest sentence on when the team pays
off (independent subtasks, each benefiting from a focused prompt/toolset) and when it
doesn't (this one).

### 7.6 Other improvements worth mentioning (not listed in the skill)

These fix gaps visible in the reference; a grader may count them as "better":
- **Deduplicate** the plan (`dict.fromkeys(picked.workers)`) so a repeated name doesn't run
  a worker twice.
- **Error isolation:** catch exceptions in `worker` and return an error finding, so one
  throttled Bedrock call doesn't fail the whole superstep.
- **Hard limits:** pass `config={"recursion_limit": N}` to each worker, so "at most three
  tool calls" is enforced, not just requested.
- **Reject only the gated call:** let read calls in the same turn run; deny only
  `create_access_request` (the Ex3 reference denies *every* call in that message).

---

## 8. Report and cheat prompt

The validator reports:
1. **Score** (e.g. `84 / 100`, or `107`) with one line of justification per check.
2. **What's missing or weaker** — concrete, lab-specific gaps.
3. **What's better than the reference.**

It then offers a **cheat prompt** to close the gaps — to be used **only if you're out of
time**.

---

## 9. How this maps to `code/`

| SDD requirement | Learned in |
|---|---|
| MCP tool loading, one model function | Ex1 `common.py` |
| Specialists as `create_agent` | Ex1 `agent.py` |
| StateGraph, nodes, conditional edges, reducers | Ex2 `graph.py` |
| `interrupt`, `Command`, reject path, checkpointer | Ex3 `graph.py` |
| Planner, `Send` fan-out, `operator.add`, fan-in | Ex4 `graph.py` |

The reference answer is essentially **Ex4 with Ex3's `review` gate wrapped around
`finalize`'s `create_access_request`** — which fixes Ex4's biggest weakness (an
ungated write).

---

## ⚠️ Security note

`SDD/README.md` §1 contains a **GitHub personal access token embedded in the `git clone`
URL**. Anyone holding the file can use it. If you share or push this folder, have the
token revoked/rotated (or tell the course staff if it's theirs).
