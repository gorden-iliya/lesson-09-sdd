---
name: validate-lab
description: Validate a student's Lesson 9 rebuild — a supervisor over specialist sub-agents on Lesson 8's MCP tools, with a human approval gate on the write — against the reference. Scores out of 100 (can exceed 100 if it beats the reference), reports what's missing, weaker, or better per check, and offers a cheat prompt to close the gap.
---

# Validate Lab — Lesson 9, the parallel supervisor with a human approval gate

Score a finished build — a supervisor that picks and runs specialist sub-agents over the
NovaOps MCP tools, merges their findings, and files an access request only after a human
approves — against the reference, out of 100, and report where it's missing, weaker, or
better.

## What you're validating

The student rebuilt Lesson 9's **Exercise 4 with Exercise 3's gate folded in**: a
LangGraph supervisor that decides per request which specialists to consult, runs them in
parallel over a focused subset of the provided MCP tools, merges their findings with a
reducer, and then — before the one state-changing tool fires — suspends the graph for a
human decision and resumes from that exact point. The reference is the composition of:

- the supervisor: planner, fan-out, workers, reducer, finalize → `../code/04-parallel-supervisor/graph.py`
- the human gate: `interrupt()`, the reject path, the checkpointer → `../code/03-human-in-the-loop/graph.py`
- the model + MCP tool seam → `../code/01-langchain/common.py`

The `server/` and `data/` were **provided** — Lesson 8's finished MCP server. They are
**NOT** graded; score only what the student wrote. Their deliverable is `supervisor.py`
at the root of their build repo, but judge the **shape and behavior**, not filenames or
module split.

## Locate the builds

You're running from the lesson's **reference repo**, inside its `SDD/` folder — so the
answer key is local (`../code/`) and the student's build is in a separate repo.

- **Student build:** they built in a **separate** clean repo (the
  `lesson-09-agentic-frameworks-sdd` repo they cloned, which ships only `server/` +
  `data/` + conventions). **Ask them for the path to it.** Look for `supervisor.py` at
  its root; fall back to the single `.py` outside `server/`, and ask if ambiguous. If
  they've `cd`'d there the path may be `.`.
- **Reference:** the files listed above under `../code/`. If `../code/` isn't there,
  validate structure-and-behavior only and skip the semantic comparison.

**Running anything below needs the MCP server up.** Start the student's `server/server.py`
in a separate terminal, leave it running, then run their build against it. It also needs a
working `.env` (Bedrock creds). If creds aren't available, do the structural check, skip
the checks that call Bedrock, and say so.

**If imports fail with `cannot import name 'RequestContext' from 'mcp.shared.context'`,
that's the `mcp<2` pin, not a defect in their build** — run `pip install "mcp<2"` and
carry on. Don't dock for it.

---

## Check 1 — Structural comparison (50 pts)

Read the student's code and confirm the load-bearing pieces are present.

- **Per-request team selection (10):** a planner step asks the **model** which specialists
  this request needs, and gets that answer as **structured data** (a `with_structured_output`
  / schema-constrained call over a closed set of worker names), not by parsing prose. A
  hard-coded "always run all three" list is a working build but a weaker one — the
  *dynamic* choice is the exercise; dock roughly half. Parsing worker names out of free
  text docks too (compare `plan` in `../code/04-parallel-supervisor/graph.py`).
- **Specialists with narrow toolsets (10):** each worker is its own agent (a
  `create_agent`, or a hand-built subgraph) with **its own system prompt and its own
  subset of the tools** — not one agent holding all six. Look for a spec table like
  `WORKER_SPECS`. Also check each prompt **bounds the work** ("a few tool calls, then
  report briefly"): without that a specialist reads every policy doc and the run takes
  a minute. One agent with every tool wearing three hats is the main way this check fails.
- **Parallel fan-out and a reducer merge (12):** the chosen workers run in **one parallel
  superstep** — `Send` (or an equivalent framework fan-out), *not* a `for` loop awaiting
  each worker in turn — and their results merge through an **accumulating reducer** on the
  state (e.g. `Annotated[list, operator.add]`), with a fan-in edge that waits for every
  branch before the finalize step. A sequential loop that appends to a plain list produces
  the same answer far more slowly and misses the point of the exercise: **dock heavily**.
- **A human gate on the write, including the reject path (10):** before
  `create_access_request` runs, the graph **suspends** (`interrupt()`) and surfaces the
  proposed request to the caller; read-only tool calls pass through **ungated**. On
  approve, the tool runs. On reject, two things must happen: every pending tool call gets
  a result (a denial `ToolMessage` per `tool_call_id` — an unanswered tool call is a
  broken transcript the next model turn rejects) **and** control returns to the model so
  the employee still gets an answer. Gating every tool, or a reject path that just exits,
  docks (compare `human_review` in `../code/03-human-in-the-loop/graph.py`).
- **A durable pause (5):** the graph is compiled with a **checkpointer** and driven with a
  `thread_id` in its config. Without one, `interrupt()`/resume has no state to resume
  from. An in-memory saver matches the reference; a persistent one is better (say so).
- **Tools discovered over MCP, one provider seam (3):** tools are loaded from the running
  server (via `langchain-mcp-adapters`), and the build **never imports** `server/db.py`,
  `server/rag.py`, or the server's tool functions. The Bedrock chat model is constructed
  in one small function. Importing the server's functions directly isn't a protocol
  client at all — dock the full 3 and call it out.

## Check 2 — Deterministic behavior (30 pts)

Facts you can assert with the server running.

**2a. It's a real MCP client (10).** Grep the student's build for imports of `db`, `rag`,
or `server` — there should be none. Stop the MCP server and run their build: it must fail
to connect (proving it goes over the wire), not run happily off local imports. Restart the
server and confirm the build discovers the six tools (`list_policies`, `get_policy`,
`search_knowledge_base`, `get_employee`, `check_software_subscription`,
`create_access_request`) rather than naming a hard-coded list.

**2b. The interrupt actually suspends, and only for the write (10).** Drive their graph
programmatically: invoke it on the Webex request and confirm the **first** invocation
returns without finishing — an `__interrupt__` payload (or their equivalent) carrying the
proposed `create_access_request` arguments, with the employee id and software in it, so a
human has something real to judge. Confirm resuming with an approval completes the run.
Then run a read-only request (`"what's the remote work policy?"`) end to end and confirm
it **never** interrupts — the gate is on the write, not on every tool.

**2c. Reject means nothing was written (10).** Run the Webex request and **reject** it.
Confirm: no `create_access_request` call reached the server (their trajectory print, or
instrument the run), the final answer still comes back and tells the employee it wasn't
filed, and the process exits cleanly rather than hanging on a tool call with no result.
Then run it again and **approve**, and confirm the tool returns a record with status
`pending_approval` — the write proposes, it never grants access outright.

## Check 3 — Semantic comparison (20 pts)

Run the student's build and, as the reference, `../code/04-parallel-supervisor/graph.py`
(approve path) and `../code/03-human-in-the-loop/graph.py` (the gate). Both make real
Bedrock + MCP calls — needs a working `.env` and the server running. If creds aren't
available, say so and skip this check. Confirm:

- **the team fits the request:** the Webex case consults the records/eligibility-style
  specialists (the ones that can read the employee and the subscription); a pure policy
  question consults only the knowledge-style one. A planner that dispatches the whole team
  regardless is picking nothing.
- **the workers genuinely overlap in time** — print or time them; total wall time should be
  near the slowest worker, not the sum. This is the check a sequential loop fails.
- **the merged evidence reaches the final step:** the final answer cites facts that came
  from more than one specialist (the seat/limit status *and* the employee's role or the
  approval path), not just the last one to report.
- **the answer** is grounded in what the tools returned and semantically equivalent to the
  reference's (judge equivalence, not literal match — the models are non-deterministic):
  Webex is over its seat limit, so a request is filed for approval.

---

## Scoring and report

Total the three buckets into a score **out of 100** — and **let it exceed 100** when the
build is genuinely better than the reference, e.g.:

- a **persistent** checkpointer (SQLite/Postgres) so an approval survives a process
  restart, not just the run — the reference only pauses in memory;
- a planner that also handles "no specialist needed" (a trivial request answered directly)
  instead of always fanning out;
- worker specs declared once as data so a fourth specialist is a dict entry, with no graph
  edits;
- a richer approval payload — showing the human the employee's role and the seat numbers,
  not just the raw tool arguments — or an approval that can come back *amended*;
- honest instrumentation: per-worker timings, or the token/latency cost of the team versus
  a single agent.

Report back, concretely and anchored in *this* lab (never a generic diff):

1. **Score** (e.g. `84 / 100`, or `107` if it beats the reference) with a one-line
   justification per check.
2. **What's missing or weaker**, per check — name the exact gap ("your workers run in a
   `for` loop with `await` inside, so three specialists cost three round trips instead of
   one — `Send` plus an `operator.add` reducer is what makes it a fan-out"; "your reject
   path returns `END` without answering the pending `tool_call`, so the employee is told
   nothing and a resumed transcript is malformed"; "your graph compiles without a
   checkpointer, so `interrupt()` has nothing to resume from"; "your planner returns all
   three specialists for every request, so nothing is actually being decided").
3. **What's better than the reference**, if anything — say so explicitly.

Then **offer a cheat prompt** the student can paste to bring their build up to (or past)
the reference — but tell them to use it **only if they're out of time**. Name the specific
gaps you found, e.g.:

> "In `supervisor.py`, load the MCP tools with `MultiServerMCPClient` against
> `http://127.0.0.1:9876/mcp` and build a `StateGraph` with state `{request, plan,
> findings: Annotated[list, operator.add], answer}` plus a `messages` channel for the
> gated turn. A `plan` node calls the model with `with_structured_output(Plan)` over
> `Literal['knowledge','records','eligibility']` to pick the team; a conditional edge
> returns one `Send('worker', {...})` per pick so they run in one parallel superstep. Each
> worker is a `create_agent(model, <its 1–3 tools>, system_prompt=<focused prompt ending
> 'use at most three tool calls and answer in 2-3 sentences'>)` and returns
> `{'findings': [{'agent': name, 'summary': ...}]}` so the reducer merges them. `finalize`
> synthesizes the findings and asks a `create_agent` holding only `create_access_request`
> to act — and route that agent's tool call through a `review` node first: if the call is
> `create_access_request`, `interrupt({...proposed args...})`; on approve
> `Command(goto='tools')`, on reject return one `ToolMessage('DENIED: <reason>',
> tool_call_id=...)` per pending call and `Command(goto='model')` so it still answers.
> Compile with `checkpointer=InMemorySaver()` and invoke with `config={'configurable':
> {'thread_id': <uuid>}}`, looping on `result['__interrupt__']` and resuming with
> `Command(resume={'approved': ...})`."
