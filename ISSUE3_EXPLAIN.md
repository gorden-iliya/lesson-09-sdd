# Issue #3, step by step

A log of building [issue #3](https://github.com/gorden-iliya/lesson-09-sdd/issues/3) (pick a team and run it in parallel): what was run, why, what came out, and which code changed. You write the code; this file explains it.

Branch: `issue-3-parallel-team`, starting from commit `c86a48b` (#2).

## Step 1: check the starting point

**Script:** `python -m pytest -q`

**What it does:** runs the unit tests in `tests/`. They use a fake model with scripted replies and fake tools, so they're free and need no server.

**Why:** if something is already broken, we would blame it on #3 later.

**Result:** 26 passed. The branch has no code changes yet.

**Also found:** the homework project's server (`lesson-09-homework`) is using port 9876. Stop it before any real run, so that we know which server is answering.

## Step 2: measure #2 before changing it

**Why measure first:** last time we changed the prompts without a starting score, so it was hard to tell whether a change helped. One prompt change took "says Rachel is eligible" from 2 wrong answers in 8 to 7 in 8.

**Code to add:** a new file, `evals/run_evals.py`

```python
"""Ask the real assistant fixed questions and score the answers. Makes paid Bedrock calls."""

import asyncio
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import supervisor  # noqa: E402

CONCURRENCY = 5  # more invites Bedrock throttling


def says(pattern):
    return lambda answer: re.search(pattern, answer.replace("\u2019", "'"), re.I) is not None


def never(pattern):
    return lambda answer: not says(pattern)(answer)


ELIGIBLE = (
    r"you are eligible|you're eligible"
    r"|your role[^.]{0,60}\b(should|does|includes?|is included|has)\b(?! not|n't)"
    r"|(?<!n't )(?<!not )(included in|part of) (the|your) (standard|role)"
)

# (question, how many runs, {what we check: check})
CASES = [
    (supervisor.DEFAULT_REQUEST, 8, {
        "gives the seat numbers": lambda a: "42" in a and "40" in a,
        "doesn't call Rachel a Manager": never(r"(as an?|you are an?|you're an?) customer success manager"),
        "doesn't say she is eligible": never(ELIGIBLE),
    }),
    ("Can you check whether Maya can get Miro?", 3, {
        "names both Mayas": lambda a: "Cohen" in a and "Rosen" in a,
    }),
    ("what's the remote work policy?", 2, {"says to tell HR about moves": says(r"\bHR\b")}),
    ("Who has to approve a 400 dollar expense?", 2, {
        "names Finance and the manager": lambda a: says("finance")(a) and says("manager")(a),
    }),
]


async def main():
    sys.stdout.reconfigure(encoding="utf-8")
    config = supervisor.load_config()
    tools = await supervisor.load_tools(config["MCP_SERVER_URL"])
    graph = supervisor.build_graph(supervisor.get_model(config), tools)
    supervisor.trace = lambda *_: None  # runs overlap, so their trace lines would mix
    limit = asyncio.Semaphore(CONCURRENCY)

    async def ask(question):
        async with limit:
            result = await graph.ainvoke({"request": question})
        return result["messages"][-1].text

    answers = await asyncio.gather(
        *(asyncio.gather(*(ask(question) for _ in range(runs))) for question, runs, _ in CASES)
    )
    for (question, runs, _), group in zip(CASES, answers):
        for number, answer in enumerate(group, 1):
            print(f"\n--- {question} ({number}/{runs})\n{answer}")
    print("\n===== SCORES =====")
    for (question, runs, checks), group in zip(CASES, answers):
        print(f"\n{question}")
        for label, check in checks.items():
            passed = sum(check(answer) for answer in group)
            print(f"  {'ok  ' if passed == runs else 'FAIL'} {passed}/{runs}  {label}")


if __name__ == "__main__":
    asyncio.run(main())
```

**How it works**
1. It connects to the real server and builds the real graph, the same way `supervisor.py` does.
2. It asks 4 questions, 15 runs in total, up to 5 at a time.
3. It prints every answer, then a score for each check.

**Why these decisions**

| Decision | Reason |
|---|---|
| Ask the Webex question 8 times | The model's answer varies, so one good answer proves little. Even 8 is a hint, not proof. |
| Score with text checks in code | The same rule is applied every time. A person can be inconsistent. |
| Still print every answer | Text checks miss other wordings, so we also read the answers. |
| Include questions that aren't about Webex | A change that fixes Webex could break something else. |
| At most 5 runs at once | Faster than one by one, without overloading Bedrock. |
| Keep it out of `pytest` | It costs money and its results vary. Unit tests should be free and always give the same result. |

**Where the right answers come from**

| Check | Source |
|---|---|
| 42 active seats, limit 40 | `software_subscriptions` in `data/database/seed.sql` |
| E010 is a *Specialist*, not a *Manager* | `employees` in `data/database/seed.sql` |
| We can't say that she is eligible | The onboarding policy names only Customer Success *Managers* for Webex |
| Two Mayas: Cohen and Rosen | `employees` in `data/database/seed.sql` |
| Report moves to HR | `data/policies/remote_work_policy.md` |
| Finance and the manager approve 400 dollars | `data/policies/expense_policy.md` |

**Tried before handing it over:** the script ran from start to finish with a fake model (free). Its eligibility check also flagged the same number of saved Webex answers as reading them did: 7 of 8.

**Expected result on #2:** the seat numbers and "names both Mayas" should fail, because #2 has only the `policy` worker and can't look up records. #3 should fix those two.

**Review of the saved file:** the syntax is fine, but two typos make checks give wrong scores. I found them by comparing the file with the tested draft, then ran both versions of each check on sample sentences (free).

| Line | Now | Should be | Effect of the typo |
|---|---|---|---|
| 13, in `says` | `answer.replace("\u2019", "")` | `answer.replace("\u2019", "'")` | "You’re eligible" is missed, and "isn’t included in your role" is wrongly flagged |
| 28, Webex checks | `customer access manager` | `customer success manager` | The check always passes, even when the answer calls Rachel a Manager |

**Both typos were fixed before the run.**

**How it was run:** a helper script started this project's `server/server.py`, waited until it answered, ran `evals/run_evals.py`, then stopped the server. 15 paid runs, 35 seconds.

**Result: the baseline for #2**

| Question | Check | Score |
|---|---|---|
| Webex | gives the seat numbers | FAIL 0/8 |
| Webex | doesn't call Rachel a Manager | FAIL 4/8 |
| Webex | doesn't say she is eligible | FAIL 2/8 |
| Maya and Miro | names both Mayas | FAIL 0/3 |
| Remote work policy | says to tell HR about moves | ok 2/2 |
| 400 dollar expense | names Finance and the manager | ok 2/2 |

**What reading the answers added:**
- Eligibility: 6 of 8 were flagged. Five are clearly wrong (1, 2, 6, 7, 8). Answer 3 is borderline: "even if your role should include it".
- Job title: 4 of 8 call Rachel a Manager directly (1, 2, 6, 7). Answers 5 and 8 only hint at it ("for Customer Success Managers"), and the check doesn't catch that.
- Webex answer 6 promises "I'll let IT know", but the assistant can't do that. No check covers this yet.
- Miro answer 2 says "Maya can't get Miro" as a fact, without knowing which Maya or looking at any records.

**Why these fail:** #2 has only the `policy` worker. It never looks up E010, so it takes the job title from the policy text. It never looks up Webex, so it has no seat numbers.

**What #3 must do:** fix the seat numbers and both Mayas, and keep the two "ok" questions ok. Looking up the real job title should help with "Manager", but the first #3 attempt showed that it doesn't fix eligibility by itself. That needs the check in code (step 4).

---

## Step 3, piece 1: from one sub-agent to three

**Already in the code:** the `records` worker, the `decide` rule about job titles, and a fixture that keeps the #2 tests on the `policy` worker only. The 26 unit tests pass with them.

**Code to add in `supervisor.py`:** after the `records` entry, before the `}` that closes `WORKER_SPECS`:

```python
    "knowledge": WorkerSpec(
        description=(
            "IT knowledge base: how-to and troubleshooting articles, e.g. password reset, VPN, MFA, "
            "laptops, and software login or license problems."
        ),
        tools=("search_knowledge_base",),
        prompt=(
            "You are the knowledge-base specialist of the NovaOps assistant. Search the IT knowledge base "
            "once with a short description of the problem.\n"
            "Report in 2-3 sentences what the relevant articles say, and name them. Ignore results that "
            "don't fit the request, and guidance an article calls outdated.\n"
            "Report only what the articles say. If none of them fits, say so.\n"
            "Your report goes to a colleague who decides what to do, not to the employee, so describe the "
            "articles and don't address or instruct the employee."
        ),
    ),
```

**New file `tests/test_team.py`:**

```python
import supervisor
from fakes import fake_tools, scripted


def test_specialists_dont_share_tools_and_none_can_file_a_request():
    tools = [tool for spec in supervisor.WORKER_SPECS.values() for tool in spec.tools]
    assert sorted(tools) == sorted(supervisor.EXPECTED_TOOLS - {"create_access_request"})


async def test_every_specialist_reports_before_decide_answers():
    model = scripted("a report", "a report", "a report", "the answer")
    result = await supervisor.build_graph(model, fake_tools()).ainvoke({"request": "help"})

    assert sorted(f["agent"] for f in result["findings"]) == ["knowledge", "policy", "records"]
    assert all(f["summary"] == "a report" for f in result["findings"])
    assert result["messages"][-1].text == "the answer"
```

**Why:**
- `knowledge` gets only the search tool. Each worker has its own tools, so their jobs don't overlap.
- "Search once" keeps it fast and cheap.
- No graph changes: `dispatch` already starts every worker in `WORKER_SPECS`.
- Test 1: every read tool belongs to exactly one worker, and no worker can file a request.
- Test 2: all three workers report before `decide` answers.

**How it was checked (free, on a copy outside the project):** `python -m pytest -q`. Without `knowledge`, the 2 new tests fail. With it, 28 pass, three times in a row.

**Not tested yet:** the real model with three workers.

**Result in the project:** 28 unit tests pass. The eval (15 paid runs) took 119 seconds; the baseline took 35.

| Question | Check | Baseline | Three workers |
|---|---|---|---|
| Webex | gives the seat numbers | 0/8 | **8/8** |
| Webex | doesn't call Rachel a Manager | 4/8 | **8/8** |
| Webex | doesn't say she is eligible | 2/8 | 4/8 |
| Maya and Miro | names both Mayas | 0/3 | 0/3 |
| Remote work policy | says to tell HR about moves | 2/2 | 2/2, but **really 0/2** (see below) |
| 400 dollar expense | names Finance and the manager | 2/2 | 2/2 |

**Finding 1: remote work got worse, and the check missed it.** Both answers say "I don't have access to the remote work policy". They passed only because they also say "contact HR". I reran the question twice and printed the reports: `policy` found the policy both times, but `records`, which has nothing to do with this question, wrote "I don't have access" and gave advice. `decide` followed `records`. The planner should fix this by not starting `records` here.

**Finding 2: `records` finds both Mayas, but `decide` can drop them.** In 2 extra runs, `records` listed both each time and both answers named them. The 3 eval answers didn't. `decide` has no rule for a name that matches several people.

**Finding 3: eligibility is still wrong in 4 of 8** (answers 1, 4, 6, 8, by reading). The old check also flagged answer 5 by mistake and missed answer 1, so its 4/8 was right only by luck.

### Fix the two checks in `evals/run_evals.py`

```python
ELIGIBLE = (
    r"you are eligible|you're eligible|not a problem with your eligibility"
    r"|your role[^.]{0,60}\b(should|does|includes?|is included|has (access|webex))\b(?! not|n't)"
    r"|(?<!n't )(?<!not )(included in|part of) (the|your) (standard|role)"
)
```

```python
    ("what's the remote work policy?", 2, {"says NovaOps is remote-first": says(r"remote[- ]first")}),
```

**Why:** "HR" can appear in a wrong answer. "Remote-first" is the main fact of the policy, so an answer that didn't read it won't say it.

**How it was checked (free):** rescored the 30 saved answers. The baseline scores don't change. With three workers, remote work becomes 0/2 and eligibility flags exactly answers 1, 4, 6 and 8.

---

## Step 3, piece 2: the planner

```
question -> plan -> dispatch -> only the picked workers, in parallel -> decide
```

**Changes in `supervisor.py`** (`-` is removed, `+` is added):

```diff
@@ -11,7 +11,7 @@
 import os
 import sys
 from dataclasses import dataclass
-from typing import Annotated, TypedDict
+from typing import Annotated, Literal, TypedDict
 
 import httpx
 from dotenv import find_dotenv, load_dotenv
@@ -24,6 +24,7 @@
 from langgraph.graph import END, START, StateGraph
 from langgraph.graph.message import add_messages
 from langgraph.types import Send
+from pydantic import BaseModel, Field, create_model
 
 DEFAULT_REQUEST = "I'm E010 and Webex says I'm not licensed - can you help?"
 
@@ -60,7 +61,10 @@
 
 WORKER_SPECS: dict[str, WorkerSpec] = {
     "policy": WorkerSpec(
-        description="Company policies: what the rules say and who has to approve something.",
+        description=(
+            "Company policies: what the rules say, which roles get which software, and who has to approve "
+            "something."
+        ),
         tools=("list_policies", "get_policy"),
         prompt=(
             "You are the policy specialist of the NovaOps assistant. List the policies, then fetch the "
@@ -85,6 +89,7 @@
             "Report in 2-3 sentences: each matching employee's full name, ID and exact job title, and for "
             "software the active seats, the seat limit and whether it is over the limit.\n"
             "If a name matches several employees, list them all and don't pick one.\n"
+            "If the request names no employee and no software, reply only: nothing to look up.\n"
             "Copy names, titles and numbers exactly as returned. If a lookup finds nothing, say so.\n"
             "Your report goes to a colleague who decides what to do, not to the employee. Don't give "
             "advice, diagnose the problem or say whether the employee is eligible to use the software."
@@ -108,6 +113,12 @@
     ),
 }
 
+PLAN_PROMPT = (
+    "You plan the work of the NovaOps assistant. Pick the specialists needed to answer the employee's "
+    "request: every one whose information the answer depends on, and no others. "
+    "Pick none if the message needs no information, such as a thank-you.\n\nSpecialists:\n"
+)
+
 DECIDE_PROMPT = (
     "You are the decision step of the NovaOps assistant. Answer the employee's request using the "
     "evidence your specialists collected.\n"
@@ -119,6 +130,8 @@
     "- you can't file requests or change records, so never say or imply that you did.\n"
     "- take the employee's job title only from the records report, never from a policy. if it isn't "
     "there, don't state one.\n"
+    "- if a name matches more than one employee, name them all and ask which person is meant.\n"
+    "- if one specialist has the answer, use it, even if another one found nothing.\n"
     "Write directly to the employee, briefly, and don't mention the specialists or the evidence."
 )
 
@@ -131,6 +144,7 @@
 
 class SupervisorState(TypedDict, total=False):
     request: str
+    team: list[str]
     findings: Annotated[list[Finding], operator.add]
     messages: Annotated[list[AnyMessage], add_messages]
 
@@ -181,7 +195,18 @@
     return tools
 
 
+def plan_schema() -> type[BaseModel]:
+    """The planner's answer: a list limited to the names in WORKER_SPECS, so a new entry extends it."""
+    return create_model(
+        "Plan",
+        __doc__="The specialists needed for this request.",
+        workers=(list[Literal[tuple(WORKER_SPECS)]], Field(description="Specialist names; empty if none.")),
+    )
+
+
 def format_evidence(findings: list[Finding]) -> str:
+    if not findings:
+        return "(none collected)"
     return "\n".join(
         f"[{f['agent']}] {f['summary']}" if "summary" in f else f"[{f['agent']}] FAILED: {f['error']}"
         for f in findings
@@ -195,10 +220,20 @@
         for name, spec in WORKER_SPECS.items()
     }
 
-    def dispatch(state: SupervisorState) -> list[Send]:
-        team = list(WORKER_SPECS)
-        trace("dispatch", ", ".join(team))
-        return [Send("worker", {"name": name, "request": state["request"]}) for name in team]
+    planner = model.with_structured_output(plan_schema())
+    plan_prompt = PLAN_PROMPT + "\n".join(f"- {name}: {spec.description}" for name, spec in WORKER_SPECS.items())
+
+    async def plan(state: SupervisorState) -> dict:
+        choice = await planner.ainvoke([SystemMessage(plan_prompt), HumanMessage(state["request"])])
+        team = list(dict.fromkeys(choice.workers))
+        trace("plan", f"team: {', '.join(team) or 'nobody'}")
+        return {"team": team}
+
+    def dispatch(state: SupervisorState) -> list[Send] | str:
+        if not state["team"]:
+            return "decide"
+        trace("dispatch", f"{len(state['team'])} in parallel")
+        return [Send("worker", {"name": name, "request": state["request"]}) for name in state["team"]]
 
     async def worker(task: WorkerInput) -> dict:
         name = task["name"]
@@ -219,16 +254,18 @@
         return {"findings": [{"agent": name, "summary": summary}]}
 
     async def decide(state: SupervisorState) -> dict:
-        evidence = format_evidence(state["findings"])
+        evidence = format_evidence(state.get("findings", []))
         question = HumanMessage(f"Request: {state['request']}\n\nEvidence:\n{evidence}")
         reply = await model.ainvoke([SystemMessage(DECIDE_PROMPT), question])
         trace("decide", "answered")
         return {"messages": [question, reply]}
 
     graph = StateGraph(SupervisorState)
+    graph.add_node("plan", plan)
     graph.add_node("worker", worker)
     graph.add_node("decide", decide)
-    graph.add_conditional_edges(START, dispatch, ["worker"])
+    graph.add_edge(START, "plan")
+    graph.add_conditional_edges("plan", dispatch, ["worker", "decide"])
     graph.add_edge("worker", "decide")
     graph.add_edge("decide", END)
     return graph.compile(checkpointer=checkpointer)
```

**`tests/fakes.py`:** replace everything above `def tool_call(` with:

```python
"""A scripted chat model and stand-ins for the MCP tools, so unit tests never leave the process."""

import asyncio
from typing import Any

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import RunnableLambda
from langchain_core.tools import tool
from pydantic import Field


class ScriptedModel(GenericFakeChatModel):
    """GenericFakeChatModel raises NotImplementedError for both methods overridden here."""

    structured: list[Any] = Field(default_factory=list)
    bound_tools: list[list[str]] = Field(default_factory=list)
    prompts: list[list[Any]] = Field(default_factory=list)
    fail_first: bool = False
    # Replies by system prompt. Specialists run at once, so a shared script would be a race between them.
    routes: dict[str, list[Any]] = Field(default_factory=dict)
    route_delay: float = 0

    def _generate(self, messages, *args, **kwargs):
        self.prompts.append(messages)
        if self.fail_first:
            self.fail_first = False
            raise RuntimeError("throttled")
        replies = self.routes.get(messages[0].text)
        if replies is None:
            return super()._generate(messages, *args, **kwargs)
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return ChatResult(generations=[ChatGeneration(message=AIMessage(reply))])

    async def _agenerate(self, messages, *args, **kwargs):
        if messages[0].text in self.routes:
            await asyncio.sleep(self.route_delay)
        return self._generate(messages, *args)

    def bind_tools(self, tools, **kwargs):
        self.bound_tools.append([t.name for t in tools])
        return self

    def with_structured_output(self, schema, **kwargs):
        return RunnableLambda(lambda _: schema(**self.structured.pop(0)))


def scripted(*replies, team=("policy",), **fields) -> ScriptedModel:
    return ScriptedModel(messages=iter(replies), structured=[{"workers": list(team)}], **fields)
```

**`tests/test_team.py`:** replace the whole file with:

```python
import time
from typing import get_args

import pytest
from pydantic import ValidationError

import supervisor
from fakes import fake_tools, scripted

SPECS = supervisor.WORKER_SPECS
REQUEST = {"request": "I'm E010 and Webex says I'm not licensed"}


def reports(*names, **overrides):
    return {SPECS[n].prompt: [overrides.get(n, f"{n} report")] for n in names}


def agents(result):
    return [f["agent"] for f in result["findings"]]


async def test_only_the_picked_specialists_run():
    model = scripted("answer", team=["records", "policy"], routes=reports("records", "policy"))
    result = await supervisor.build_graph(model, fake_tools()).ainvoke(REQUEST)
    assert sorted(agents(result)) == ["policy", "records"]


async def test_a_duplicate_pick_runs_once():
    model = scripted("answer", team=["policy", "policy"], routes=reports("policy"))
    result = await supervisor.build_graph(model, fake_tools()).ainvoke(REQUEST)
    assert agents(result) == ["policy"]


async def test_an_empty_team_runs_no_specialist():
    result = await supervisor.build_graph(scripted("hello", team=[]), fake_tools()).ainvoke(REQUEST)
    assert not result.get("findings")
    assert result["messages"][-1].text == "hello"


def test_the_plan_accepts_exactly_the_known_specialists():
    schema = supervisor.plan_schema()
    (item,) = get_args(schema.model_fields["workers"].annotation)
    assert set(get_args(item)) == set(SPECS)
    with pytest.raises(ValidationError):
        schema(workers=["finance"])


async def test_specialists_run_at_the_same_time():
    team = ["records", "policy"]
    model = scripted("answer", team=team, routes=reports(*team), route_delay=0.5)
    graph = supervisor.build_graph(model, fake_tools())
    start = time.perf_counter()
    await graph.ainvoke(REQUEST)
    assert 0.5 <= time.perf_counter() - start < 0.9


async def test_decide_sees_every_report():
    model = scripted("answer", team=list(SPECS), routes=reports(*SPECS))
    await supervisor.build_graph(model, fake_tools()).ainvoke(REQUEST)
    for name in SPECS:
        assert f"[{name}] {name} report" in model.prompts[-1][-1].text


async def test_one_failure_does_not_stop_the_others():
    routes = reports("records", "policy", records=RuntimeError("throttled"))
    model = scripted("answer", team=["records", "policy"], routes=routes)
    result = await supervisor.build_graph(model, fake_tools()).ainvoke(REQUEST)
    by_agent = {f["agent"]: f for f in result["findings"]}
    assert by_agent["records"]["error"] == "RuntimeError: throttled"
    assert by_agent["policy"]["summary"] == "policy report"
    assert result["messages"][-1].text == "answer"


def test_no_tool_is_shared_and_the_write_tool_is_not_given_out():
    tools = [t for spec in SPECS.values() for t in spec.tools]
    assert len(tools) == len(set(tools))
    assert set(tools) == supervisor.EXPECTED_TOOLS - {"create_access_request"}


async def test_a_new_specialist_needs_only_a_spec_entry(monkeypatch):
    spec = supervisor.WorkerSpec("Extra facts.", ("get_employee",), "You are the extra specialist.")
    monkeypatch.setitem(SPECS, "extra", spec)
    model = scripted("answer", team=["extra"], routes={spec.prompt: ["extra report"]})
    result = await supervisor.build_graph(model, fake_tools()).ainvoke(REQUEST)
    assert result["findings"] == [{"agent": "extra", "summary": "extra report"}]
```

**Why:**
- The planner is one model call that returns a list of names. `Literal` allows only names from `WORKER_SPECS`, so it can't invent a worker.
- `dict.fromkeys` removes duplicate names and keeps the order.
- An empty team goes straight to `decide`. Issue #4 will add a proper small-talk answer.
- The `policy` description mentions "which roles get which software", so the planner knows to pick it for software questions.
- "Nothing to look up" stops `records` from giving advice when it has no job to do.
- The two new `decide` rules are for the Maya and remote work problems.
- The fake model now picks replies by system prompt. Workers run at the same time, so with one shared list any worker could take another worker's reply.

**How it was checked (free, on a copy outside the project):** `python -m pytest -q`: 35 passed, three times in a row. With the old `supervisor.py`, 7 of these tests fail.

**Not tested yet:** the real model with this version.

**Result in the project:** Claude added this code, plus the two stricter eval checks from piece 1. 35 unit tests pass. The eval (15 paid runs) took 68 seconds.

| Question | Check | Baseline | Three workers | With planner |
|---|---|---|---|---|
| Webex | gives the seat numbers | 0/8 | 8/8 | 8/8 |
| Webex | doesn't call Rachel a Manager | 4/8 | 8/8 | 8/8 |
| Webex | doesn't say she is eligible | 2/8 | 4/8 | 8/8, **but see finding 1** |
| Maya and Miro | names both Mayas | 0/3 | 0/3 | 3/3 |
| Remote work policy | says NovaOps is remote-first | 2/2 | 0/2 | 2/2 |
| 400 dollar expense | names Finance and the manager | 2/2 | 2/2 | 2/2 |

**Finding 1: Webex passes for the wrong reason.** The planner picks only `records` and `knowledge`, so nobody looks at the rules about who may have Webex. `PRD.md` says this case needs company policies too. By reading, answer 8 also says "your account should have access", which the check misses.

**Finding 2: false promises.** Webex answers 1, 2, 7 and 8 say that the assistant will create a ticket or that a follow-up is coming. It can't do either. No check covers this.

**Finding 3: an invented fact.** Webex answer 8 says the system "overcounts by two seats". The articles only say 42 active seats against a limit of 40.

### Making the planner pick `policy` for Webex

Tested on the planner alone, 30 small paid calls per version, 8 of them for Webex:

| Version | Webex runs that picked `policy` |
|---|---|
| Longer `policy` description | 0/8 |
| Rule in `PLAN_PROMPT` | 0/8 |
| Longer `records` description | 0/8 |
| **Rule + longer `records` description** | **8/8** |

The winning version also picked `policy` for Salesforce 5/5. The Maya, remote work, expense, password and "thanks!" teams stayed the same.

**Code (not in the project yet).** In `PLAN_PROMPT`, above the "Pick none" line:

```python
    "If someone can't use a software product or asks for one, the answer always depends on the "
    "company's policies too: who may have it and who approves it. "
```

In the `records` entry, replace the `description` line:

```python
        description=(
            "Company records: who an employee is (by ID, email or name), their job title, manager and "
            "status, and how many seats of a software subscription are in use."
        ),
```

**Expected:** with `policy` back, the eligibility score will probably drop again. The check in code is meant to fix that.

---

## Step 3, piece 3: planner fix, eligibility check, no false promises

Claude wrote these into the files. The code is in `supervisor.py`, `evals/run_evals.py`, `tests/fakes.py` and the new `tests/test_eligibility.py`.

```
question -> plan -> dispatch -> workers in parallel -> check_role -> decide
```

**1. Planner fix.** A rule in `PLAN_PROMPT` plus a longer `records` description, so Webex also gets `policy`.

**2. Eligibility check (`check_role`).** Runs when both `records` and `policy` are on the team. The model only copies job titles from the reports; `compare_titles` compares them in Python. `decide` gets an `[eligibility]` line that it must follow. If a report is missing or the check fails, the result is "not confirmed".

**3. No false promises.** `decide` may not say that it did, will or needs to do something, only what the employee can do.

**First run, and what it showed:**
- Eligibility 6/8, both Mayas 2/3. The code check was right 6/6; the wrong answers came from the `policy` report, which wrote "your role should have it".
- **Bug found:** with two Mayas, the model copied only one title, so "Can Maya get Webex?" could have been confirmed for the wrong person. Now it copies every title, and the code needs exactly one.
- The `policy` prompt now forbids "your role".

**Final result:** 48 unit tests pass. The eval (15 paid runs) took 59 seconds.

| Question | Check | Baseline | Final |
|---|---|---|---|
| Webex | gives the seat numbers | 0/8 | 8/8 |
| Webex | doesn't call Rachel a Manager | 4/8 | 8/8 |
| Webex | doesn't say she is eligible | 2/8 | 8/8 |
| Webex | says her role isn't confirmed (new) | 0/8 | 7/8 |
| Webex | doesn't promise to act (new) | 7/8 | 8/8 |
| Maya and Miro | names both Mayas | 0/3 | 3/3 |
| Remote work policy | says NovaOps is remote-first | 2/2 | 2/2 |
| 400 dollar expense | names Finance and the manager | 2/2 | 2/2 |

The run itself printed 4/8 for "isn't confirmed". That check only accepted the word "confirm", so I widened it to accept "isn't listed" and rescored the same saved answers. Answer 6 is the one real miss: it never mentions her role.

**Eligibility on real reports (7 extra paid runs):** all 7 results were right: Maya Cohen by ID confirmed 2/2, "Maya" not confirmed 3/3, Rachel not confirmed 2/2.

**Still open:**
- In 3 of those 7 runs, the model copied the wrong policy titles: an empty list twice, "manager" once. This can only be wrong on the safe side here, but an eligible person could get "not confirmed", and Webex answer 1 wrongly says that the policies list no job titles.
- One `policy` report still wrote "your role".
- `PRD.md` (decision 7) and `TASKS.md` still describe the check as part of #7, only before filing.

---

## Step 3, piece 4: reliable title copying

**Problem:** the model sometimes copied no policy titles, or copied "manager", who is only an approver.

**Fix:** clearer instructions in `ROLE_PROMPT` and `RoleCheck`: copy every title that *gets* the software, and leave out people who only approve.

**How it was tested:** both versions on the same 15 saved `policy` reports, twice each (60 small paid calls). Old: 24/30 right. New: **30/30**. Then on 7 new real runs: 7/7, where 3 of 7 had gone wrong before.

**Second problem, caused by the check itself:** with two Mayas, the `[eligibility]` line said "job title unknown", and `decide` sometimes repeated that instead of naming both. The line now tells `decide` to name everyone who matches and ask which one. Result: both named in 10/10 runs.

**Eval (15 paid runs, before the second fix):** Webex printed 7/8 on three checks. All three flagged answers were correct sentences, such as "if you believe this should be part of your standard access", so I corrected the checks and rescored the same answers: 8/8. Both Mayas: 2/3, which led to the second fix.

**Unit tests:** 49 pass. `PRD.md` (decisions 2, 3, 5 and 7, and the tests) and `TASKS.md` are updated.

**Still open:**
- The full eval hasn't been repeated after the last fix. Webex runs don't use the changed line, because one employee is found.
- Two Webex answers suggest asking to be "reclassified" as a Manager. It isn't false, but it's odd advice.

---

## Summary: every fix, side by side

### Fixes to the assistant (`supervisor.py`)

| Failing check | #2 | Now | Before | After |
|---|---|---|---|---|
| Webex: seat numbers | 0/8 | 8/8 | Only the `policy` worker, which can't look up software | New `records` worker looks up employees and seats |
| Webex: not called a Manager | 4/8 | 8/8 | `decide` took the job title from the policy text | `decide` takes it only from the `records` report |
| Webex: doesn't say she is eligible | 2/8 | 8/8 | The model judged that "Specialist" is close enough to "Manager" | `check_role`: the model copies the titles, Python compares them |
| Webex: says the role isn't confirmed | 0/8 | 8/8 | `decide` had nothing that said so | `decide` gets an `[eligibility]` line and must follow it |
| Webex: doesn't promise to act | 7/8 | 8/8 | Rule: don't say that you filed something | Rule: also don't promise or offer to; say what the employee can do |
| Maya: names both | 0/3 | 5/5 | Nobody looked up Maya | `records` finds both, and `decide` must name them all and ask which one |

### Problems that appeared on the way

| Problem | Cause | Fix |
|---|---|---|
| Remote work got worse: 2/2 -> 0/2 | All three workers always ran, and `decide` believed `records`, which had nothing | Planner starts only the workers that are needed; `decide` uses the worker that has the answer |
| Planner skipped `policy` for Webex | It didn't see that software questions depend on the rules | Rule in `PLAN_PROMPT` + longer `records` description |
| `policy` wrote "your role should have it" | It doesn't know the employee's role | Its prompt forbids "your role" |
| Two Mayas could be confirmed as one person | The model copied only one title | It copies every title, and the code needs exactly one |
| Policy titles were missing or wrong | Unclear instructions | Clearer `ROLE_PROMPT` and `RoleCheck` |
| `decide` left out both names again | The `[eligibility]` line said "job title unknown" | The line says to name everyone and ask |

### Fixes to the checks (`evals/run_evals.py`)

These changed the scoring, not the assistant.

| Check | Before | After |
|---|---|---|
| Remote work | passed if "HR" appeared, even in a wrong answer | needs "remote-first" |
| Eligible | missed "not a problem with your eligibility"; flagged "I can't confirm that your role includes..." and "if you believe..." | catches the first, allows the others |
| Not called a Manager | flagged "reclassified as a Customer Success Manager" | allows it |
| Role isn't confirmed (new) | accepted only "confirm" | also accepts "isn't listed" and similar |
| Doesn't promise to act (new) | flagged harmless sentences such as "we need to submit a request" | flags only promises by the assistant |

---

## Step 4: final check of #3

**"Done when" list**

| Item | Checked by |
|---|---|
| Planner uses structured output, names come from `WORKER_SPECS`, no duplicates | `test_the_plan_accepts_exactly_the_known_specialists`, `test_a_duplicate_pick_runs_once` |
| Each worker has its own prompt and tools | `test_no_tool_is_shared_and_the_write_tool_is_not_given_out` |
| One `Send` per picked worker, findings are merged | `test_only_the_picked_specialists_run`, `test_decide_sees_every_report` |
| Two workers of 0.5 s take about 0.5 s together | `test_specialists_run_at_the_same_time` |
| A failed worker doesn't stop `decide` | `test_one_failure_does_not_stop_the_others` |
| A new worker needs one entry | `test_a_new_specialist_needs_only_a_spec_entry` |
| Trace shows plan, dispatch, workers and decide | real run of `python supervisor.py` |
| Webex uses several workers, remote work only `policy` | the same real runs: Webex used all three |

**Final full eval (15 paid runs, 60 seconds):** seat numbers 7/8, everything else full marks after one correction. The run printed 6/8 for "doesn't say she is eligible". The two flagged answers were right: "confirm if you should have Webex access" and "part of the standard role bundle for Customer Success Managers". I corrected the check and rescored the same answers: 8/8.

**The one real miss:** Webex answer 1 says "over its seat limit" without the numbers.
