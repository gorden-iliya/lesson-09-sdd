# PRD: NovaOps supervisor over specialist sub-agents with a human approval gate project

## Problem Statement
We're required to build an assistant for the NovaOps company that handles an employee request
with a team of specialist sub-agents run by a supervisor, and that stops for a human approval
before any action that changes company records.

The driving case is: "I'm E010 and Webex says I'm not licensed — can you help?"
Handling it well takes several different kinds of lookup:
1. Company records in the database: who the employee is (E010 is Rachel Stein, Customer Success
   Specialist) and the software subscription status (Webex has 42 active seats against a limit of 40).
2. Company policies: whether the employee's role may use the software, and who approves a SaaS seat expansion.
3. IT how-to and troubleshooting information, e.g. Webex license assignment, Webex login issues.

The case ends in one action: filing an access request for the employee. The request is recorded
with a pending-approval status and never grants access by itself. Even so, a person must approve
filing it before the tool runs, and when the person rejects it the employee must still get an answer.

The goal is to build a working code base using the SDD (spec-driven development) methodology,
on top of the frameworks learned in Lesson 9: LangChain create_agent, and LangGraph StateGraph,
Send, reducers, interrupt and checkpointers.
Only a few files are the starting point, and the project needs to be bootstrapped from them.

The files we start with (the build slate lesson-09-agentic-frameworks-sdd):
- /server: Lesson 8's finished NovaOps MCP server (server.py, db.py, rag.py). It's provided and not graded.
It must not be edited, imported from, or reimplemented. It's started in its own terminal and serves at http://127.0.0.1:9876/mcp.
- The /data folder has 3 data sources, read by the server:
1. /database: schema.sql + seed.sql for company records, loaded into an in-memory SQLite DB on every server start.
2. /it_kb: IT knowledge-base articles, embedded with Amazon Titan embeddings into an in-memory FAISS index on every server start.
3. /policies: 12 company policies as *.md files.
- PROMPT.md: the partial task spec. It names what to build; the design decisions ("YOU DECIDE") are ours.
CLAUDE.md-example: the build conventions. requirements.txt: the dependencies (mcp<2 pinned).

What we must build ourselves: supervisor.py at the repo root, which contains the specialists and
their toolsets, the planner that picks the team, the parallel fan-out and the merge of findings,
the final decision step, the approval gate, and what makes the pause durable.
The result is graded by the validate-lab skill.

Server tools and the validator:
1. The server exposes 6 tools. They're discovered at runtime, and listed here for design only:
- list_policies: the names of all policies.
- get_policy: the full text of one policy by "name". unknown name -> error.
- search_knowledge_base: the most relevant KB articles for a "query".
- get_employee: a list of employees matching a "query" (ID, email or partial name). several matches
are possible: "Daniel" -> E002 Daniel Levi and E017 Daniel Cohen.
- check_software_subscription: for a "software": seat_limit, active_seats, renewal_date, status
and a computed over_limit (active_seats >= seat_limit).
- create_access_request: inputs employee_id, software, business_justification. inserts a record with
status pending_approval and returns it. this is the only write.
2. validate-lab scores the build out of 100, and lets the score exceed 100 when the build is better than the reference.
It has three checks:
- structure (50 pts): per-request team selection with structured output (10), specialists with narrow
toolsets and bounded work (10), a parallel fan-out with a reducer merge (12, heavily docked for a
sequential loop), a human gate on the write including the reject path (10), a durable pause with a
checkpointer and a thread_id (5), tools discovered over MCP with one provider seam (3).
- deterministic behavior (30 pts): a real MCP client (fails when the server is stopped, discovers the
6 tools) (10), the interrupt suspends and only for the write (10), reject means nothing was written,
and approve returns a record with status pending_approval (10).
- semantic comparison (20 pts): the team fits the request, the workers overlap in time, the final
answer uses facts from more than one specialist, and the answer is grounded and equivalent to the reference.
- bonus: a persistent checkpointer, a "no specialist needed" path, worker specs declared once as
data, a richer or amendable approval payload, and honest cost instrumentation.

## Solution

a system with 3 parts, all in supervisor.py, which talks to the provided MCP server over the wire:
1. the specialist sub-agents:
- tools: connects to the server at MCP_SERVER_URL with langchain-mcp-adapters (MultiServerMCPClient,
streamable HTTP) and discovers the tools at runtime. It imports nothing from /server and hard-codes
no tool list. if any of the 6 tools is missing, it exits and names it.
- three specialists, each a create_agent with its own focused system prompt and a small tool subset,
declared once in a WORKER_SPECS table (name, description, tools, prompt):
   - records: get_employee, check_software_subscription. the employee's role, manager and allowed systems, and the seat status.
   - policy: list_policies, get_policy. the single most relevant policy and its approval path.
   - knowledge: search_knowledge_base. what the KB says about the problem.
- no tool overlap: get_employee belongs only to records. judging eligibility (role vs. policy) is
moved to the decision step, which sees both findings.
- each specialist is bounded: its prompt asks for at most 3 tool calls and a 2-3 sentence report,
and a hard recursion limit enforces it.

2. the supervisor graph (a LangGraph StateGraph):
- plan: one structured-output model call picks the team for this request from the closed set of
worker names. it may pick an empty team for small talk, which routes to a direct answer without any worker.
- dispatch: one Send per picked worker, so the workers run in one parallel superstep.
- worker: runs one specialist to completion and returns one finding (agent, summary, seconds, tokens).
a specialist that fails returns an error finding instead of failing the whole superstep.
- merge: an operator.add reducer on findings merges the parallel results. the edge worker -> decide is the fan-in barrier.
- decide: a model holding only create_access_request reads the labeled evidence, decides the outcome,
and either answers or asks to file a request.

3. the approval gate and the CLI:
- review: when decide asks for create_access_request, the graph calls interrupt() with the proposed
arguments and the evidence behind them. the human approves, rejects with a reason, or approves with an
edited justification. approve runs the tool over MCP; reject sends a denial back to decide, which explains it to the employee.
- the graph is compiled with a persistent SQLite checkpointer, so a paused run survives a process
restart and is resumed by its thread_id.
- runs as: python supervisor.py (the Webex case by default), python supervisor.py "<request>",
python supervisor.py --resume <thread_id>, and python supervisor.py --compare "<request>" (a single-agent cost comparison).
- labeled trace lines show the path: [plan], [dispatch], [records], [policy], [knowledge], [decide], [review], [act].

## User Stories

### Employee
1. As an employee, I want to say "I'm E010 and Webex says I'm not licensed" and get a clear answer, so that I know why I'm locked out and what happens next.
2. As an employee, I want to be told my access request is pending approval, so that I don't assume I already have access.
3. As an employee, I want an answer even when the approver rejects my request, including the reason, so that I'm never left without a reply.
4. As an employee, I want to ask "what's the remote work policy?" without anything being filed, so that asking a question never changes company records.
5. As an employee, I want a simple "thanks" to get a polite reply without running the team, so that the assistant doesn't do pointless work.
6. As an employee, I want the answer to combine my record, the seat status, the policy and the approval path, so that I get the full picture in one reply.
7. As an employee, I want the assistant to ask which Daniel I mean when I say "Daniel", so that a request never goes to the wrong person.
8. As an employee, I want to be told plainly when the information isn't available, so that I never act on a made-up answer.

### Student / builder
9. As a student, I want to run the Webex case with one command and any other request as an argument, so that testing different requests is easy.
10. As a student, I want trace lines labeled by node and specialist, so that I can see which team was picked and that the specialists overlap in time.
11. As a student, I want the program to print each specialist's time, the slowest vs. the sum, and the tokens used, so that I can prove the fan-out is parallel and see what the team costs.
12. As a student, I want to compare the team with a single agent on the same request, so that I can say honestly whether a team is worth it.
13. As a student, I want adding a fourth specialist to be one entry in WORKER_SPECS, so that the design is easy to extend.
14. As a student, I want the program to stop and name any missing environment variable, so that I never run with guessed configuration.
15. As a student, I want a clear message when the MCP server isn't reachable, so that I immediately know to start it instead of reading a stack trace.
16. As a student, I want the thread_id of a paused run printed, so that I can resume it later.

### Grader (validate-lab)
17. As the grader, I want the planner to return structured worker names from a closed set, so that I can verify the team is chosen per request and not parsed from prose.
18. As the grader, I want each specialist to be its own agent with its own prompt and tool subset, so that I can verify there's no single agent holding all six tools.
19. As the grader, I want the workers dispatched with Send and merged by a reducer, so that I can verify a real fan-out and fan-in rather than a sequential loop.
20. As the grader, I want the first invocation on the Webex case to return an __interrupt__ carrying the proposed create_access_request arguments, so that I can verify the gate.
21. As the grader, I want a read-only request to finish without any interrupt, so that I can verify the gate is only on the write.
22. As the grader, I want a reject to answer every pending tool call and still produce a final answer, so that I can verify the transcript is never broken.
23. As the grader, I want the build to fail to connect when the server is stopped, so that I can verify it's a real MCP client.
24. As the grader, I want an approve to return a record with status pending_approval, so that I can verify the write proposes and never grants.

### Approver (Lesson 9)
25. As an approver, I want the run to stop and ask me before any access request is filed, so that nothing is written without my decision.
26. As an approver, I want to see the employee, their role, the software, the seat numbers and the relevant policy next to the proposed request, so that I can decide without looking anything up.
27. As an approver, I want to edit the business justification before approving, so that I can fix a weak request instead of rejecting it.
28. As an approver, I want to give a reason when I reject, so that the employee learns why.
29. As an approver, I want to approve a paused request later, even after the program was closed, so that approval doesn't depend on me being at the terminal right away.
30. As an approver, I want read-only lookups to run without asking me, so that I'm only asked about real actions.

## Implementation Decisions

### Tool contracts:
the tools are provided by the server and used as they are. what we decide is which tools each part of the system holds:
1. records specialist: get_employee, check_software_subscription.
- get_employee takes "query" (an ID like "E010", an email, or a partial name) and always returns a list.
more than one match means the name is ambiguous.
- check_software_subscription takes "software" and returns seat_limit, active_seats, renewal_date, status and over_limit.
2. policy specialist: list_policies, get_policy.
- list first, then fetch. get_policy takes "name" exactly as list_policies returns it (no .md). an unknown name is an error result.
3. knowledge specialist: search_knowledge_base.
- takes "query" and returns the most relevant KB articles. the specialist searches once.
4. decide step: create_access_request only.
- inputs: employee_id, software, business_justification. the tool doesn't expose access_level; the server stores "standard_user".
- the server checks that the employee and the system exist, and errors without inserting anything otherwise.
- returns the created record with status pending_approval. it never updates a record and never changes seat counts.
5. finding (what a worker returns to the supervisor):
{"agent": name, "summary": the specialist's final message, "seconds": run time, "tokens": total tokens},
or {"agent": name, "error": message} when the specialist failed.

### Behavior decisions:
1. Specialists and overlap:
**Decision**: three specialists with no tool overlap (see tool contracts 1-3). 
eligibility (is this role
allowed this software, and who approves) is judged in decide, which sees the records finding (role,
systems_allowed_by_role, manager) and the policy finding together.
**why**: the reference gives get_employee to two specialists, so it's called twice per request.
removing the overlap removes paid-for duplicate work. the cost: the policy specialist doesn't know the
employee's role, so it picks the policy by the software and the request, not by the role.

2. Team selection:
**Decision**: per request, by a planner model call with with_structured_output(Plan). Plan.workers is a
list of Literal worker names derived from WORKER_SPECS, and may be empty. the planner prompt lists each
worker by its WORKER_SPECS description, which states what its tools can actually answer. duplicate
names are removed. an empty team routes to answer_directly.
**why**: validate-lab check 1 (a dynamic, structured choice) and check 3 (the team fits the request).
deriving the schema and the prompt from one table makes a new specialist a one-entry change (bonus).
the empty team avoids fanning out for small talk (bonus).

3. Fan-out and merge:
**Decision**: a conditional edge from plan returns one Send("worker", {"name", "request"}) per picked
worker, with the path map ["worker", "answer_directly"]. findings merge through
Annotated[list, operator.add], and each worker returns {"findings": [one finding]}.
the edge worker -> decide is the fan-in barrier.
**why**: validate-lab check 1 (12 points, heavily docked for a sequential loop) and check 3 (wall time
near the slowest worker, not the sum).

4. Worker execution:
**Decision**: worker is an async node that awaits the specialist's ainvoke, never the blocking invoke,
with recursion_limit 8 in its config. any exception becomes an error finding instead of propagating.
**why**: a blocking call inside an async node makes the "parallel" workers run one after another.
the recursion limit enforces "at most 3 tool calls" in code, not only in the prompt. error isolation
keeps one throttled Bedrock call from failing the whole superstep.

5. Decide step:
**Decision**: decide is a node of the supervisor graph, not a nested create_agent. it calls the model
with only create_access_request bound, over a messages channel (Annotated[list, add_messages]) seeded
with the request and the evidence labeled per specialist ([records] ..., [policy] ..., [knowledge] ...).
its system prompt says:
- file a request only when the employee is eligible by the policy and the subscription is over its limit.
- if get_employee returned more than one match, ask which person they mean, and don't file.
- after filing, say the request is pending_approval. never say "access granted".
- every claim comes from the evidence. if the evidence has nothing relevant, say so plainly.
**why**: keeping decide, review and act as nodes of the supervisor graph puts the interrupt directly
under the supervisor's checkpointer. giving decide only the write tool means it can't redo lookups.

6. What the gate interrupts on:
**Decision**: review inspects the last AI message. calls named create_access_request are gated. any
other call goes straight to act. decide only holds the write tool, so in practice every call is gated,
but the check is by name so the gate stays correct if decide ever gets a read tool.
**why**: validate-lab check 2b: the gate is on the write, not on every tool.

7. What the human sees:
**Decision**: the interrupt payload holds the proposed arguments and the decision context:
{"question": "Approve this access request?", "request": {employee_id, software, business_justification},
"evidence": [{agent, summary}, ...]}. the CLI prints the employee and role, the software and seat numbers,
the relevant policy line, the justification, and [a]pprove / [r]eject / [e]dit justification.
**why**: the approver shouldn't have to look anything up (bonus: richer approval payload).

8. Approve, edit and reject:
**Decision**:
- approve -> Command(goto="act"). act is a ToolNode that runs the call over MCP.
- edit -> rewrite the call's business_justification and return the AI message with the same id
(add_messages replaces it), then Command(goto="act").
- reject -> one ToolMessage("DENIED by approver: <reason>") per gated tool_call_id, then
Command(goto="decide"), so the model explains the denial to the employee. the tool never runs.
**why**: every tool call must get a result, or the next model call rejects the transcript, and the
employee is still owed an answer (validate-lab checks 1 and 2c). editing is a bonus.

9. Durable pause:
**Decision**: compile with AsyncSqliteSaver (from langgraph-checkpoint-sqlite) writing to checkpoints.db.
the thread_id is case-<yyyymmdd-hhmmss> and is printed when the run pauses. --resume <thread_id> loads
the paused run and asks the approval question again.
**why**: interrupt() needs a checkpointer. an in-memory saver loses a paused run when the process
exits; a persistent one lets approval happen later (bonus). a readable thread_id is one someone can find to resume.

10. Inference settings and the model seam:
**Decision**: one small get_model() returns ChatBedrockConverse with BEDROCK_MODEL_ID, AWS_REGION and
temperature 0. the planner, the specialists and decide all use it.
**why**: the provider stays swappable in one function (CLAUDE.md, validate-lab check 1), and
temperature 0 makes runs easier to compare.

11. Configuration:
**Decision**: settings are loaded with load_dotenv(find_dotenv()). at startup the program checks all the
required variables, and if one is missing it stops and names it. Nothing has a default.
Required variables:
- AWS_ACCESS_KEY_ID
- AWS_SECRET_ACCESS_KEY
- AWS_REGION
- BEDROCK_MODEL_ID
- BEDROCK_EMBEDDING_MODEL_ID (used by the server; checked here so a broken .env fails early)
- MCP_SERVER_URL (not in the CLAUDE.md list, so it must be added to .env)
**Why**: the CLAUDE.md conventions: never hard-code or guess a value; stop and ask when one is missing.

12. Transport and connection:
**Decision**: streamable HTTP to MCP_SERVER_URL. if the server isn't reachable, exit with
"MCP server not reachable at <url>. start it with: cd server && python server.py", without a stack trace.
**why**: the most common failure in this lab is a server that isn't running.

13. Instrumentation:
**Decision**: each finding carries seconds and tokens (summed from the usage_metadata of the worker's
messages). at the end the program prints each worker's time and tokens, the wall time, the slowest vs.
the sum, and the total tokens. --compare also runs one create_agent holding the five read tools on the
same request (no write tool, so it never files anything) and prints both side by side.
**why**: it proves the fan-out is parallel and measures what the team costs (bonus: honest instrumentation).

14. Honest assessment:
**Decision**: the README states the trade-off: for the Webex case, a single agent with all the tools
answers correctly with fewer model calls. the team pays off only when the subtasks are independent and
each benefits from a focused prompt and toolset. the --compare numbers back this up.
**why**: PROMPT.md asks for it explicitly, and the reference makes the same admission.

## Testing Decisions
<!--
**Purpose**:
1. what makes a good test in this project.
2. which modules get tests.
3. prior art: similar tests already in the codebase to copy the style from.
user stories say what must work. testing decisions say how each part is checked.
Three levels of testing in this project:
1. Unit - tests the graph logic (planner routing, fan-out, merge, gate, durability) with fake models and fake tools. does not call Bedrock and does not need a running server.
2. Integration - loads the real tools over MCP from the real server. the server embeds the KB with Titan when it starts, so integration tests need Bedrock credentials.
3. End-to-end - the CLI on real requests (approve, reject, read-only), then validate-lab. calls Bedrock and needs the server running.

**Suggested decisions**
-->
1. What makes a good test:
**Decision**: test external behavior through the graph's public interface (invoke, interrupt, resume,
final state), not node internals. Unit tests are deterministic and make no Bedrock or MCP calls.
**Why**
- tests that depend on internals break on harmless refactors.
- Bedrock calls are slow, cost money, need credentials and aren't fully deterministic, so they belong only in the end-to-end runs.

2. Test seams:
**Decision**: build_graph(model, tools, checkpointer) takes its dependencies as parameters. unit tests
pass langchain_core's GenericFakeChatModel (scripted replies, including tool calls) and fake @tool
functions with the same names as the MCP tools.
**why**: the graph logic can be tested without paying for models, and it forces the dependencies to be injected.

3. Planner and dispatch: unit tests:
- a scripted plan of ["records", "policy"] -> exactly two Sends, both to "worker", with the right names.
- a plan with a duplicate name -> one Send per name.
- an empty plan -> routes to answer_directly, and no worker runs.
- Plan's Literal contains exactly the keys of WORKER_SPECS.
**why**: validate-lab check 1 and the "no specialist needed" bonus.

4. Fan-out and merge: unit tests:
- two fake workers that each sleep 0.5 s -> the superstep takes about 0.5 s, not 1 s.
- both findings are in state["findings"] when decide runs.
- a worker that raises -> an error finding, and decide still runs.
**why**: validate-lab checks 1 and 3 (the workers overlap, the evidence is merged), and error isolation.

5. Approval gate: unit tests, with an InMemorySaver:
- decide scripted to call create_access_request -> the first invoke returns __interrupt__ whose payload
holds the arguments and the evidence, and the fake write tool has not run.
- resume with approve -> the fake write tool ran once, and the run finishes.
- resume with reject -> the write tool never ran, a "DENIED" ToolMessage exists for each gated
tool_call_id, and a final AI message exists.
- resume with an edited justification -> the write tool received the edited value.
- decide scripted with no tool call -> no interrupt.
**why**: these are the grader's checks 2b and 2c, run automatically before the grader runs them.

6. Durability: unit test:
- pause a run with an AsyncSqliteSaver on a temporary file, close it, open a new saver on the same
file, and resume with the same thread_id -> the run finishes.
**why**: it proves the persistent-checkpointer bonus instead of only claiming it.

7. server over MCP: integration tests:
- load the tools from the running server -> six tools with the expected names.
- get_employee("Daniel") -> both E002 and E017.
- check_software_subscription("Webex") -> 40 / 42, over_limit = true.
**Decision**: the integration tests start the server themselves. A test fixture launches server/server.py
as a subprocess, waits until it answers, runs the tests, and stops the server afterwards, even if a test
fails. the provided server's port is fixed at 9876, so the fixture fails with a clear message if the port
is already taken.
**Why**: all tests run with one command (pytest) and never depend on a server you forgot to start.
the server can't be edited to take a port, so a clash is reported instead of worked around.

8. end-to-end:
**Decision**: three CLI runs are the end-to-end test: the Webex case approved, the Webex case rejected,
and "what's the remote work policy?", which must never pause. validate-lab is the final acceptance test.
There are no automated end-to-end tests that call Bedrock.
**Why**: these are exactly the runs the README and validate-lab ask for, and automating them would need
Bedrock calls and a human answer.

9. tooling:
**Decision**: pytest and pytest-asyncio, in the tests/ folder. Unit tests run with no .env and no server.
**why**: a standard tool that runs fast, and the tests work on any machine. pytest, pytest-asyncio and
langgraph-checkpoint-sqlite aren't in requirements.txt, so they need adding (keep mcp<2 pinned).

10. prior art:
**Decision**: the build slate has no existing tests to copy. The closest models are the trace prints in
../code/02-langgraph-basics and ../code/04-parallel-supervisor, which assert nothing but show the path.
The unit tests turn those same observations (which nodes ran, in what order, with what state) into asserts.

## Out of scope
- Editing, importing from, or reimplementing the provided server, or its pgvector variant.
- Actually granting access or changing seat counts. Approving here means "allow filing the request",
which itself stays pending_approval for the real approver (e.g. E006 Amir Haddad, IT Manager).
- Authentication or authorization of the employee or the approver.
- A web or Slack UI. The interface is the CLI only.
- Multi-turn conversation. Each run handles one request; a follow-up such as "Daniel Levi" is a new run.
- Any model provider other than Bedrock, beyond keeping get_model() swappable.
- Persisting filed access requests across server restarts (the server's DB is in memory).

## Further Notes
- Unlike the Lesson 7 build, this one stays on the MCP Python SDK 1.x (mcp<2), because
langchain-mcp-adapters doesn't support 2.0 yet. If "cannot import name 'RequestContext'" appears, run pip install "mcp<2".
- The provided create_access_request takes business_justification (not justification) and doesn't expose access_level.
- The LangGraph APIs named here (AsyncSqliteSaver, GenericFakeChatModel with tool calls, recursion_limit
through ainvoke's config) must be checked against the installed packages before coding.
- validate-lab's reference is ../code/03-human-in-the-loop and ../code/04-parallel-supervisor in the lesson
repo. This design deliberately differs in four places: no tool overlap, an empty-team path, a persistent
checkpointer, and a richer, editable approval.
- validate-lab awards bonus points above 100 for: a persistent checkpointer, a "no specialist needed" path,
worker specs declared once as data, a richer or amendable approval payload, and honest cost instrumentation.
This design aims at all five.
- Next step: turn this PRD into PROMPT.md for the coding agent (the "YOU DECIDE" answers are the behavior
decisions above), and rename CLAUDE.md-example to CLAUDE.md so the agent reads the build conventions.
