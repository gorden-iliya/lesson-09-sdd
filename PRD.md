# PRD: NovaOps supervisor over specialist sub-agents with a human approval gate project

## Problem Statement
We're required to build an assistant for the NovaOps company that handles an employee request with a team of specialist sub-agents run by a supervisor, and that stops for a human approval before any action that changes company records.

The driving case is: "I'm E010 and Webex says I'm not licensed - can you help?"
Handling it well takes several different kinds of lookup:
1. Company records in the database: who the employee is (E010 is Rachel Stein, Customer Success Specialist) and the software subscription status (Webex has 42 active seats against a limit of 40).
2. Company Policies: whether the employee's role may use the software, and who approves a SaaS seat expansion.
3. IT how-to and troubleshooting information, e.g. Webex license assignment, Webex login issues.

The case ends in one action: filing an access request for the employee. The request is recorded with pending-approval status and never grants access by itself. Even so, a person must approve filing it before the tool runs, and when the person rejects it the employee must still get an answer.

The goal is to build a working code base using the SDD methodology, on top of the frameworks learned in lesson 9: LangChain create_agent, and LangGraph StateGraph, Send, reducers, interrupt and checkpointers.
Only a few files are the starting point, and the project needs to be bootstrapped from them.

What we must build ourselves: supervisor.py at the repo root, which contains the specialists and their toolsets, the planner that picks the team, the parallel fan-out and the merge of findings, the final decision step, the approval gate, and what makes the pause durable.
The result is graded by the validate-lab skill.

Server tools and the validator:
The server exposes 6 tools. They're discovered at runtime, and listed here for design only:
- list_policies: the names of all policies.
- get_policy: the full text of one policy by "name". unknown name -> error.
- search_knowledge_base: the most relevant KB articles for a "query".
- get_employee: a list of employees matching a "query" (ID, email or partial name).
several matches are possible: "Daniel" -> E002 Daniel Levi and E017 Daniel Cohen.
- check_software_subscription: for a "software": seat_limit, active_seats, renewal_date, status and a computed over_limit (active_seats >= seat_limit).
- create_access_request: inputs employee_id, software, business_justification. 
inserts a record with status pending_approval and returns it. this is the only write.

## Solution

a system with 3 parts, all in supervisor.py, which talks to the provided MCP server over the wire:
1. the specialist sub-agents:
- tools: connects to the server at MCP_SERVER_URL with langchain-mcp-adapters (MultiServerMCPClient, streamable HTTP) and discovers the tools at runtime. It imports nothing from the /server and hard-codes no tool list. If any of the 6 tools is missing, it exits and names it.
- three specialists, each a create_agent with its own focused system prompt and small tool subset, declared once in a WORKER_SPECS table (name, description, tools, prompt):
    - records: get_employee, check_software_subscription. the employee's role, manager and status, and the seat status.
    - policy: list_policies, get_policy. the most relevant policy and any approval it requires. for a software request, also the access management policy (approvals) and the onboarding policy (which roles get the software), fetched in one turn.
    - knowledge: search_knowledge_base. what the KB says about the problem.
- no tool overlap: get_employee belongs only to records. eligibility (role vs policy) is checked after the specialists report, using both findings (see decision 7).
- each specialist is bounded: its prompt asks for a few tool calls (policy: the list plus at most 3 policies; the others: at most 3) and a 2-3 sentence report, and a hard recursion limit enforces it.

2. the supervisor graph (a LangGraph StateGraph):
- plan: one structured-output model call picks the team for this request from the closed set of worker names (the specialist agents). it may pick an empty team for small talk, which routes to a direct answer without any worker.
- dispatch: one Send per picked worker, so the workers run in one parallel superstep.
- worker: runs one specialist to completion and returns one finding (agent, summary, seconds, tokens).
a specialist that fails returns an error finding instead of failing the whole superstep.
- merge: an operator.add reducer on findings merges the parallel results. the edge worker -> check_role is the fan-in barrier.
- check_role: when both records and policy reported, code checks whether a policy names the employee's exact job title. decide gets the result as an [eligibility] line (see decision 7).
- decide: a model holding only create_access_request reads the labeled evidence, decides the outcome, and either answers or asks to file a request.

3. the approval gate and the CLI:
- the approver sees the result of check_role (see decision 7).
- review: when decide asks for create_access_request, the graph calls interrupt() with the proposed arguments and the evidence behind them. the human approves, rejects with a reason, or approves with an edited justification. approve runs the tool over MCP; reject sends a denial back to decide, where code tells the employee.
- the graph is compiled with a persistent SQLite checkpointer, so a paused run survives a process restart and is resumed by its thread_id.
- runs as: python supervisor.py (the Webex case by default), python supervisor.py "<request>", python supervisor.py --resume <thread_id>, and python supervisor.py --compare "<request>" (a single-agent cost comparison).
- labeled trace lines show the path: [plan], [dispatch], [records], [policy], [knowledge], [answer_directly], [decide], [review], [act].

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
- get_employee takes "query" (an ID like "E010", an email, or a partial name) and always returns a list. more than one match means the name is ambiguous.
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
1. Specialists and overlaps:
**Decision**: three specialists with no tool overlap (see tool contracts 1-3).
eligibility (is this role allowed this software, and who approves) is checked by check_role, from the records finding (role, manager, status) and the policy finding together. get_employee doesn't return the systems a role is allowed, so eligibility can't always be confirmed; the approver decides in that case (see decisions 5 and 7).
**why**: the reference gives get_employee to two specialists, so it's called twice per request. removing the overlap removes paid-for duplicate work. the cost: the policy specialist doesn't know the employee's role, so it picks the policy by the software and the request, not by the role.

2. Team selection:
**Decision**: per request, by a planner model call with with_structured_output(Plan). Plan.workers is a list of Literal worker names derived from WORKER_SPECS, and may be empty. the planner prompt lists each worker by its WORKER_SPECS description, which states what its tools can actually answer. it also has one rule: a question about using or getting software always depends on the policies too. without that rule and a records description that mentions the job title, the planner skipped policy in the Webex case every time.
duplicate names are removed. an empty team routes to answer_directly, which makes one model call with its own short prompt and no tools, so small talk can't file a request.
**why**: validate-lab check 1 (a dynamic, structured choice) and check 3 (the team fits the request).
deriving the schema and the prompt from one table makes a new specialist a one-entry change (bonus).
the empty team avoids fanning out for small talk (bonus)

3. Fan-out and merge:
**Decision**: a conditional edge from plan returns one Send("worker", {"name": ..., "request": ...}) per picked worker, with the path map ["worker", "answer_directly"]. findings merge through Annotated[list, operator.add], and each worker returns {"findings": [one finding]}. the edge worker -> check_role is the fan-in barrier, and check_role -> decide follows it.
**why**: validate-lab check 1 (12 points, heavily docked for a sequential loop) and check 3 (wall time near the slowest worker, not the sum)

4. Worker execution:
**Decision**: worker is an async node that awaits the specialist's ainvoke, never the blocking invoke, with recursion_limit 8 in its config. any exception becomes an error finding instead of propagating.
**why**: a blocking call inside an async node makes the "parallel" workers run one after another. the recursion limit allows at most 3 rounds of tool calls in code, not only in the prompt (one round can hold several calls).
error isolation keeps one throttled Bedrock call from failing the whole superstep.

5. Decide step:
**Decision**: decide is a node of the supervisor graph, not a nested create_agent. it calls the model with only create_access_request bound, over a messages channel (Annotated[list, add_messages]) seeded with the request and the evidence labeled per specialist ([records] ..., [policy] ..., [knowledge] ...).
its system prompt says:
- file a request when the employee is identified and active, they need the software, and no policy forbids it. free seats or a full subscription don't change this; report the seat status either way.
- the [eligibility] line is final. if it says not confirmed, say that you couldn't confirm that the employee's role includes the software, and never imply that it does.
- never say a policy covers the employee's role unless it names that exact job title. a similar title doesn't count (a policy that names "Support Manager" says nothing about a "Support Engineer"). if the title isn't named, still file; the approver is warned separately.
- the write tool is only bound when the evidence doesn't show several matching employees. check_role counts them and sets "ambiguous" in the state. with the prompt rule alone, the model once proposed a request for one of two people named Maya.
- if get_employee returned more than one match, name them all, ask which person they mean, and don't file. the [eligibility] line repeats this, because decide sometimes left the names out.
- after the approver decides, code writes the whole answer, without a model call: the request ID, the status, the warning if the role isn't confirmed, and the seat numbers, or the exact reason for a rejection. the model sometimes left facts out, added reasons that the approver never gave, or added its own ideas about what happens next. never say "access granted", or that someone will notify or contact the employee.
- every claim comes from the evidence. if the evidence has nothing relevant, say so plainly.
- don't state a cause as fact unless the evidence confirms it for this employee or software. a policy describing what can happen doesn't show that it did happen.
- never say that a request exists, is queued or is being handled unless the evidence shows it.
- never promise an action that no tool can do, such as creating a ticket or contacting someone. tell the employee what they can do.
**why**: keeping decide, review and act as nodes of the supervisor graph puts the interrupt directly under the supervisor's checkpointer. giving decide only the write tool means it can't redo lookups.

6. What the gate interrupts on:
**Decision**: review inspects the last AI message. calls named create_access_request are gated. any other call goes straight to act. decide only holds the write tool, so in practice every call is gated, but the check is by name so the gate stays correct if decide ever gets a read tool.
**why**: validate-lab check 2b: the gate is on the write, not on every tool.

7. What the human sees:
**Decision (eligibility check)**: a check_role node runs between the workers and decide, only when both records and policy are on the team, so the answer to the employee and the approval prompt use the same result. one structured-output call copies titles from the evidence: RoleCheck {employee_titles (one per employee found), policy_titles (titles that get the requested software according to the policy), seats (active seats and limit per software, kept only if the numbers are in the [records] finding)}. code, not the model, compares them: confirmed only on an exact match, ignoring case and a plural "s", and only if the title really appears in the [records] and [policy] findings. a missing finding, a failed call, or more than one matching employee means not confirmed. it never blocks filing.
the result is stored in the state and added to the interrupt payload as "eligibility": {confirmed, employee_title, policy_titles}, and the CLI prints "NOT CONFIRMED" with the titles the policies name when confirmed is false. if there is no result, the payload says not confirmed.
**why**: when the prompt alone asked for this warning, the model left it out every time in the Webex case (8 of 8 runs). it runs before decide because decide also told employees that they were eligible when they weren't. check_role is separate from review because a node restarts from its first line on resume, which would repeat the paid model call; act -> decide doesn't run it again either. the cost: one small extra model call per request that needs both records and policy.

**Decision**: the interrupt payload holds the proposed arguments and the decision context: {"question": "Approve this access request?", "request": {employee_id, software, business_justification},
"eligibility": {...}, "evidence": [{agent, summary or error}, ...]}. the CLI prints the employee and role, the software, the eligibility result, the records report (with the seat numbers), the policy report, the justification, and [a]pprove / [r]eject / [e]dit justification.
**why**: the approver shouldn't have to look anything up (bonus: richer approval payload).

8. Approve, edit and reject:
**Decision**:
- approve -> Command(goto="act"). act is a ToolNode that runs the call over MCP (a failed call becomes a message, so the employee is told that nothing was filed), then the edge act -> decide tells the employee the request is pending approval (see decision 5).
- edit -> rewrite the call's business_justification and return the AI message with the same id (add_messages replaces it), then go to act. only the justification can change, because the checks were made for the proposed employee and software. an empty text is refused.
- reject -> one ToolMessage("DENIED by approver: <reason>") for that tool_call_id ("no reason given" if it's empty), then Command(goto="decide"), where code gives the employee the exact reason, without a model call. the tool never runs.
- with several requests in one turn, each one is decided separately. only the approved calls go to act (Send("act", approved calls)), and the rejected ones get their DENIED message.
**why**: every tool call must get a result, or the next model call rejects the transcript, and the employee is still owed an answer (validate-lab checks 1 and 2c). editing is a bonus.

9. Durable pause:
**Decision**: compile with AsyncSqliteSaver (from langgraph-checkpoint-sqlite) writing to checkpoints.db.

the thread_id is case-<yyyymmdd-hhmmss> and is printed when the run pauses. --resume <thread_id> loads the paused run and asks the approval question again. an unknown ID, or a run that isn't waiting for approval, gives a clear message, so a decided request can't be filed twice.
**why**: interrupt() needs a checkpointer. an in-memory saver loses a paused run when the process exits; a persistent one lets approval happen later (bonus). a readable thread_id is one someone can find to resume.

10. Inference settings and the model seam:
**Decision**: one small get_model() returns ChatBedrockConverse with BEDROCK_MODEL_ID, AWS_REGION and temperature 0. the planner, the specialists and decide all use it.
**why**: the provider stays swappable in one function (CLAUDE.md, validate-lab check 1), and temperature 0 makes runs easier to compare.

11. Configuration:
**Decision**: settings are loaded with load_dotenv(find_dotenv()). at startup the program checks all the required variables, and if one is missing it stops and names it. Nothing has a default.
required variables:
- AWS_ACCESS_KEY_ID
- AWS_SECRET_ACCESS_KEY
- AWS_REGION
- BEDROCK_MODEL_ID
- BEDROCK_EMBEDDING_MODEL_ID (used by the server; checked here so a broken .env fails early)
- MCP_SERVER_URL (not in the CLAUDE.md list, so it must be added to .env)
**why**: the CLAUDE.md conventions: never hard-code or guess a value; stop and ask when one is missing.

12. Transport and connection:
**Decision**: streamable HTTP to MCP_SERVER_URL. if the server isn't reachable, exit with "MCP server not reachable at <url>. start it with: cd server && python server.py", without a stack trace.
**why**: the most common failure in this lab is a server that isn't running.

13. Instrumentation:
**Decision**: each finding carries seconds and tokens (summed from the usage_metadata of its model calls with a callback, so a specialist that fails halfway counts too). at the end the program prints each worker's time and tokens, the wall time of the parallel worker step (from dispatch to the last finding, so waiting for the human isn't counted), the slowest vs. the sum, and the specialists' total tokens. --compare also runs one create_agent holding the five read tools on the same request (no write tool, so it never files anything) and prints time, tokens and model calls side by side, one run after the other. the team's cost counts every model call, and it stops at the approval question, so --compare never files anything.
**why**: it proves the fan-out is parallel and measures what the team costs (bonus: honest instrumentation).

14. Honest assessment:
**Decision**: the README states the trade-off: for the Webex case, a single agent with all the read tools is faster and needs fewer model calls and tokens, but in the measured runs it wrongly said or implied that the employee's role includes Webex (5 of 5). the team was right because code compares the titles, which a single agent could use too. the team pays off only when the subtasks are independent and each benefits from a focused prompt and toolset. the --compare numbers back this up.
**why**: PROMPT.md asks for it explicitly, and the reference makes the same admission.

## Testing Decisions

1. What makes a good test:
**Decision**: test external behavior through the graph's public interface (invoke, interrupt, resume, final state), not node internals. Unit tests are deterministic and make no Bedrock or MCP calls.
**why**:
- tests that depend on internals break on harmless refactors.
- Bedrock calls are slow, cost money, need credentials and aren't fully deterministic, so they belong only in the end-to-end runs, plus the embedding calls the server makes at startup in the integration tests.

2. Test seams:
**Decision**: build_graph(model, tools, checkpointer) takes its dependencies as parameters. unit tests pass a small subclass of langchain_core's GenericFakeChatModel (scripted replies, including tool calls; it must implement bind_tools and with_structured_output, which the base class doesn't support) and fake @tool functions with the same names as the MCP tools.
**why**: the graph logic can be tested without paying for models, and it forces the dependencies to be injected.

3. Planner and dispatch: unit tests:
- a scripted plan of ["records", "policy"] -> exactly two Sends, both to "worker", with the right names.
- a plan with a duplicate name -> one Send per name
- an empty plan -> routes to answer_directly, no worker runs, and no tool is offered.
- Plan's Literal contains exactly the keys of WORKER_SPECS.
**why**: validate-lab check 1 and the "no specialist needed" bonus.

4. Fan-out and merge: unit tests:
- two fake workers that each sleep 0.5 s -> the superstep takes about 0.5 s, not 1 s.
- both findings are in state["findings"] when decide runs.
- a worker that raises -> an error finding, and decide still runs.
**why**: validate-lab checks 1 and 3 (the workers overlap, the evidence is merged), and error isolation.

5. Approval gate: unit tests with an InMemorySaver:
- decide scripted to call create_access_request -> the first invoke returns __interrupt__ whose payload holds the arguments and the evidence, and the fake write tool has not run.
- resume with approve -> the fake write tool ran once, and the run finishes.
- resume with reject -> the write tool never ran, a "DENIED" ToolMessage exists for each gated tool_call_id, and a final AI message with the exact reason exists, without another model call.
- resume with an edited justification -> the write tool received the edited value once, and the edited message replaced the original.
- decide scripted with no tool call -> no interrupt.
- two requests in one turn -> each one needs its own approval, and only the approved one is filed.
- two matching employees -> the write tool isn't offered to the model.
- policy names only a similar title (Manager vs Specialist) -> the payload has eligibility.confirmed = false, and the run still pauses for approval.
- policy names the exact title, singular or plural -> eligibility.confirmed = true.
- a copied title that isn't in the evidence, two employees with the same name, or a failed RoleCheck call -> eligibility.confirmed = false.
**why**: these are the grader's checks 2b and 2c, run automatically before the grader runs them.

6. Durability: unit test:
- pause a run with an AsyncSqliteSaver on a temporary file, close it, open a new saver on the same file, and resume with the same thread_id -> the run finishes.
- resume a run that was already decided, or an unknown thread_id -> a clear message, and nothing is filed.
**why**: it proves the persistent-checkpointer bonus instead of only claiming it.

7. server over MCP: integration tests:
- load the tools from the running server -> six tools with the expected names.
- get_employee("Daniel") -> both E002 and E017.
- check_software_subscription("Webex") -> seat_limit = 40, active_seats = 42, over_limit = true.
**Decision**: The integration tests start the server themselves. A test fixture launches server/server.py as a subprocess, waits until it answers, runs the tests, and stops the server afterwards, even if a test fails. the provided server's port is fixed at 9876, so the fixture fails with a clear message if the port is already taken, and leaves the other program running. pytest -m "not integration" runs the unit tests alone.
**why**: all tests run with one command (pytest) and never depend on a server you forgot to start. the server can't be edited to take a port, so a clash is reported instead of worked around. the server embeds the KB with Titan when it starts, so these tests need a working .env with AWS credentials; the unit tests don't.

8. end-to-end:
**Decision**: three CLI runs are the end-to-end test: the Webex case approved, the Webex case rejected, and "what's the remote work policy?", which must never pause. validate-lab is the final acceptance test.
there are no automated end-to-end tests that call Bedrock.
**why**: these are exactly the runs the README and validate-lab ask for, and automating them would need Bedrock calls and a human answer.

9. tooling:
**Decision**: pytest and pytest-asyncio, in the tests/ folder. Unit tests run with no .env and no server.
**why**: a standard tool that runs fast, and the tests work on any machine. pytest, pytest-asyncio and langgraph-checkpoint-sqlite aren't in requirements.txt, so they need adding (keep mcp<2 pinned).

10. prior art:
**Decision**: the build slate has no existing tests to copy. the closest models are the trace prints in ../code/02-langgraph-basics and ../code/04-parallel-supervisor, which assert nothing but show the path. the unit tests turn those same observations (which nodes ran, in what order, with what state) into asserts.

## Out of scope
- Editing, importing from, or reimplementing the provided server, or its pgvector variant.
- Actually granting access or changing seat counts. Approving here means "allow filing the request", which itself stays pending_approval for the real approver (e.g. E006 Amir Haddad, IT Manager).
- Authentication or authorization of the employee or the approver.
- A web or Slack UI. the interface is CLI only.
- Multi-turn conversation. Each run handles one request; a follow-up such as "Daniel Levi" is a new run.
- Any model provider other than Bedrock, beyond keeping get_model() swappable.
- Persisting filed access requests across server restarts (the server's DB is in memory)

