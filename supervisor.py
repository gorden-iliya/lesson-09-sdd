"""NovaOps assistant: a supervisor over specialist sub-agents, using the tools of a running MCP server.

Run:
  python supervisor.py                                  # the Webex case
  python supervisor.py "what's the remote work policy?"
  python supervisor.py --resume case-20261227-093000    # decide on a paused request later
  python supervisor.py --compare "what's the remote work policy?"  # the team against a single agent
"""

import argparse
import asyncio
import json
import operator
import os
import re
import sys
import textwrap
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal, TypedDict

import httpx
from dotenv import find_dotenv, load_dotenv
from langchain.agents import create_agent
from langchain_aws import ChatBedrockConverse
from langchain_core.callbacks import BaseCallbackHandler, get_usage_metadata_callback
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import BaseTool
from langchain_mcp_adapters.client import MultiServerMCPClient
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode
from langgraph.types import Command, Send, interrupt
from pydantic import BaseModel, Field, create_model

DEFAULT_REQUEST = "I'm E010 and Webex says I'm not licensed - can you help?"

# Next to this file, so --resume finds it from any folder.
CHECKPOINT_DB = Path(__file__).resolve().parent / "checkpoints.db"

REQUIRED_ENV = (
    "AWS_ACCESS_KEY_ID",
    "AWS_SECRET_ACCESS_KEY",
    "AWS_REGION",
    "BEDROCK_MODEL_ID",
    "BEDROCK_EMBEDDING_MODEL_ID",  # used by the server; checked here so a broken .env fails early
    "MCP_SERVER_URL",
)

# Only for a clear startup error. What the tools do and accept is discovered from the server.
EXPECTED_TOOLS = frozenset({
    "list_policies",
    "get_policy",
    "search_knowledge_base",
    "get_employee",
    "check_software_subscription",
    "create_access_request",
})

# The only tool that changes data, so it never runs before a person approves the call.
WRITE_TOOL = "create_access_request"

# A model turn and a tool turn are one graph step each, so 8 leaves room for three rounds of
# tool calls plus the report. It stops a specialist that ignores its prompt.
SPECIALIST_RECURSION_LIMIT = 8


@dataclass(frozen=True)
class WorkerSpec:
    description: str  # what the planner reads when it picks a team
    tools: tuple[str, ...]
    prompt: str


WORKER_SPECS: dict[str, WorkerSpec] = {
    "policy": WorkerSpec(
        description=(
            "Company policies: what the rules say, which roles get which software, and who has to approve "
            "something."
        ),
        tools=("list_policies", "get_policy"),
        prompt=(
            "You are the policy specialist of the NovaOps assistant. List the policies, then fetch the "
            "most relevant one. If the request is about access to software, also fetch the access "
            "management policy (who approves access) and the onboarding policy (which roles get which "
            "software). Fetch them all in one turn, at most three policies.\n"
            "Report in 2-3 sentences: name each policy, what it says about the request, and any approval "
            "it requires for this kind of access or request. For a software request, name the job titles "
            "the policies list for that software, or say that they list none, and say who approves ordinary "
            "(non-admin) access.\n"
            "You don't know the employee's job title. Never say or imply that a role, or the access that "
            "comes with it, is theirs, so don't write \"your role\".\n"
            "Copy job titles, amounts and conditions exactly as written.\n"
            "Report only what the policy text says. If no policy covers the request, say so.\n"
            "Your report goes to a colleague who decides what to do, not to the employee. Don't give "
            "advice, suggest next steps, diagnose the problem or fill in details the policy doesn't state."
        ),
    ),
    "records": WorkerSpec(
        description=(
            "Company records: who an employee is (by ID, email or name), their job title, manager and "
            "status, and how many seats of a software subscription are in use."
        ),
        tools=("get_employee", "check_software_subscription"),
        prompt=(
            "You are the records specialist of the NovaOps assistant. Look up every employee and every "
            "software product the request names, all in one turn.\n"
            "Report in 2-3 sentences: each matching employee's full name, ID, exact job title and status, and for "
            "software the active seats, the seat limit and whether it is over the limit.\n"
            "If a name matches several employees, list them all and don't pick one.\n"
            "If the request names no employee and no software, reply only: nothing to look up.\n"
            "Copy names, titles and numbers exactly as returned. If a lookup finds nothing, say so.\n"
            "Your report goes to a colleague who decides what to do, not to the employee. Don't give "
            "advice, diagnose the problem or say whether the employee is eligible to use the software."
        ),
    ),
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
}

PLAN_PROMPT = (
    "You plan the work of the NovaOps assistant. Pick the specialists needed to answer the employee's "
    "request: every one whose information the answer depends on, and no others. "
    "If someone can't use a software product or asks for one, the answer always depends on the "
    "company's policies too: who may have it and who approves it. "
    "Pick none if the message needs no information, such as a thank-you.\n\nSpecialists:\n"
)

ROLE_PROMPT = (
    "Copy job titles from the two reports exactly as written. Fill in the two lists separately: who the "
    "employee is, and which titles the policies give the software to. Don't judge whether they match. "
    "Leave a list empty only if the report names no such title.\n"
    "Also copy the seat numbers from the records report."
)

DECIDE_PROMPT = (
    "You are the decision step of the NovaOps assistant. Answer the employee's request using the "
    "evidence your specialists collected.\n"
    "- every claim comes from the evidence. if the evidence has nothing relevant, say so plainly.\n"
    "- don't state a cause as fact unless the evidence confirms it for this employee or software. "
    "a policy describing what can happen doesn't show that it did happen.\n"
    "- never say that a request exists, is queued or is being handled unless the evidence shows it.\n"
    "- if a specialist failed, say that this information isn't available right now.\n"
    "- the only action you can take is to call create_access_request. when the records show exactly one "
    "employee, who is active, and that employee can't use a software product or needs it, always call it "
    "before you answer, unless a policy forbids the software. never refuse because the role isn't confirmed "
    "or the subscription is full: you don't decide about access, a person reviews every request. call it "
    "once, without announcing it, and put the need and the seat status in the justification.\n"
    "- don't call it for a question that only asks for information, or if a name matches several employees.\n"
    "- you can't create tickets, contact anyone or change records, so never say that you did, will or need "
    "to, and don't offer to. tell the employee what they can do themselves.\n"
    "- take the employee's job title only from the records report, never from a policy. if it isn't "
    "there, don't state one.\n"
    "- the [eligibility] line, if there is one, is final. it is about what you tell the employee, not about "
    "whether to file. if it says not confirmed, say in your answer that you couldn't "
    "confirm that the employee's role includes the software, and never say or imply that it does or "
    "that they should have access.\n"
    "- if a name matches more than one employee, name them all and ask which person is meant.\n"
    "- if one specialist has the answer, use it, even if another one found nothing.\n"
    "Write directly to the employee, briefly, and don't mention the specialists or the evidence."
)


SMALL_TALK_PROMPT = (
    "You are the NovaOps assistant. Reply to the employee's message in one or two short, friendly sentences. "
    "You can look up company policies, employee and software records and IT help articles, and prepare a "
    "software access request that a person approves.\n"
    "Nothing was looked up for this message, so don't state any company facts and don't say that anything was "
    "done. If the message asks for something specific, ask them to say what they need."
)

# Only for --compare. It carries the specialists' main instructions, so the comparison is fair.
SINGLE_AGENT_PROMPT = (
    "You are the NovaOps assistant. Look up what the employee's request needs with your tools, in as few turns "
    "as you can, and then answer the employee directly and briefly.\n"
    "- if the request is about access to software, look up the employee, the software's seats, the access "
    "management policy (who approves access), the onboarding policy (which roles get which software) and the "
    "IT knowledge base.\n"
    "- every claim comes from what you looked up. if you found nothing relevant, say so plainly.\n"
    "- for software, give the active seats and the seat limit.\n"
    "- take the employee's job title only from the employee record. if the policies don't list exactly that "
    "title for the software, say that you couldn't confirm that their role includes it.\n"
    "- if a name matches more than one employee, name them all and ask which person is meant.\n"
    "- you can't file requests, create tickets, contact anyone or change records, so never say that you did or will."
)

DENIED = "DENIED by approver: "


class Finding(TypedDict, total=False):
    agent: str
    summary: str
    error: str
    seconds: float
    tokens: int


class Seats(BaseModel):
    software: str
    active: int
    limit: int


class RoleCheck(BaseModel):
    """Job titles and seat numbers copied word for word from the reports."""

    employee_titles: list[str] = Field(
        description="The job title of every employee in the records report, one entry per employee."
    )
    policy_titles: list[str] = Field(
        description=(
            "Every job title that gets the requested software according to the policy report, for example "
            "because it is in that title's standard bundle or baseline access. Include them even if the "
            "employee has another title. Leave out people who only approve requests."
        )
    )
    seats: list[Seats] = Field(
        description="Active seats and seat limit of every software product in the records report."
    )


class Eligibility(TypedDict):
    confirmed: bool
    employee_title: str
    policy_titles: list[str]


class SupervisorState(TypedDict, total=False):
    request: str
    team: list[str]
    findings: Annotated[list[Finding], operator.add]
    dispatched_at: float
    parallel_seconds: float  # from dispatch to the last report, so waiting for the approver isn't in it
    eligibility: Eligibility
    seats: list[dict]
    ambiguous: bool  # several employees match, so nobody knows who the request is for
    messages: Annotated[list[AnyMessage], add_messages]


class WorkerInput(TypedDict):
    name: str
    request: str


def trace(label: str, text: str) -> None:
    print(f"[{label}] {text}", flush=True)


def load_config() -> dict[str, str]:
    load_dotenv(find_dotenv())
    missing = [name for name in REQUIRED_ENV if not os.environ.get(name, "").strip()]
    if missing:
        raise SystemExit(f"Missing required environment variable(s): {', '.join(missing)}. Add them to .env.")
    return {name: os.environ[name] for name in REQUIRED_ENV}


def get_model(config: dict[str, str]) -> BaseChatModel:
    return ChatBedrockConverse(
        model=config["BEDROCK_MODEL_ID"], region_name=config["AWS_REGION"], temperature=0
    )


def _is_connection_error(exc: BaseException) -> bool:
    # The MCP client runs in a task group, so a refused connection arrives inside an ExceptionGroup.
    if isinstance(exc, BaseExceptionGroup):
        return any(_is_connection_error(inner) for inner in exc.exceptions)
    return isinstance(exc, (httpx.ConnectError, httpx.ConnectTimeout))


async def load_tools(url: str) -> list[BaseTool]:
    client = MultiServerMCPClient({"novaops": {"transport": "streamable_http", "url": url}})
    try:
        tools = await client.get_tools()
    except Exception as exc:
        if _is_connection_error(exc):
            raise SystemExit(
                f"MCP server not reachable at {url}. start it with: cd server && python server.py"
            ) from None
        raise
    missing = EXPECTED_TOOLS - {tool.name for tool in tools}
    if missing:
        raise SystemExit(f"The MCP server at {url} is missing tool(s): {', '.join(sorted(missing))}.")
    return tools


def plan_schema() -> type[BaseModel]:
    """The planner's answer: a list limited to the names in WORKER_SPECS, so a new entry extends it."""
    return create_model(
        "Plan",
        __doc__="The specialists needed for this request.",
        workers=(list[Literal[tuple(WORKER_SPECS)]], Field(description="Specialist names; empty if none.")),
    )


def format_evidence(findings: list[Finding]) -> str:
    if not findings:
        return "(none collected)"
    return "\n".join(
        f"[{f['agent']}] {f['summary']}" if "summary" in f else f"[{f['agent']}] FAILED: {f['error']}"
        for f in findings
    )


def normalize_title(title: str) -> str:
    return title.strip().lower().removesuffix("s")


def compare_titles(check: RoleCheck, records: str, policy: str) -> Eligibility:
    # The model treats similar titles as equal, so it only copies them and code compares. A title that
    # isn't in the report was made up, so it doesn't count. Several employees mean we don't know who asks.
    title = check.employee_titles[0] if len(check.employee_titles) == 1 else ""
    if normalize_title(title) not in records.lower():
        title = ""
    allowed = {normalize_title(t) for t in check.policy_titles if normalize_title(t) in policy.lower()}
    return {
        "confirmed": bool(title.strip()) and normalize_title(title) in allowed,
        "employee_title": title,
        "policy_titles": check.policy_titles,
    }


def format_eligibility(eligibility: Eligibility) -> str:
    if not eligibility["employee_title"]:
        return (
            "[eligibility] not confirmed: the records don't point to one employee. if several match, first "
            "name them all with their job titles and ask which one is meant."
        )
    verdict = "confirmed" if eligibility["confirmed"] else "not confirmed"
    return (
        f"[eligibility] {verdict}: the employee's job title is {eligibility['employee_title']}; "
        f"the policies name {', '.join(eligibility['policy_titles']) or 'no job titles'} for this software."
    )


def check_seats(seats: list[Seats], records: str) -> list[dict]:
    """Keeps only numbers that really are in the report."""
    numbers = set(re.findall(r"\d+", records))
    return [s.model_dump() for s in seats if {str(s.active), str(s.limit)} <= numbers]


def was_filed(message: AnyMessage) -> bool:
    return isinstance(message, ToolMessage) and message.status == "success" and not message.text.startswith(DENIED)


def format_outcome(messages: list[AnyMessage], eligibility: Eligibility | None, seats: list[dict]) -> str:
    """The answer after a decision. Code writes it, because the model left facts out and added its own ideas."""
    calls = {call["id"]: call["args"] for m in messages if isinstance(m, AIMessage) for call in m.tool_calls}
    lines = []
    for message in messages:
        if not isinstance(message, ToolMessage):
            continue
        software = calls[message.tool_call_id].get("software", "the software")
        if message.text.startswith(DENIED):
            reason = message.text.removeprefix(DENIED).rstrip(".")
            lines.append(f"Your request for {software} was not approved, and nothing was filed. Reason: {reason}.")
            continue
        if message.status == "error":
            lines.append(f"Your request for {software} couldn't be filed because of an error.")
            continue
        try:
            record = json.loads(message.text)
        except ValueError:
            record = {}
        status = record.get("status", "pending_approval").replace("_", " ")
        lines.append(f"Request {record.get('request_id', '(no ID)')} for {software} is filed. Status: {status}.")
        if eligibility and not eligibility["confirmed"] and eligibility["employee_title"]:
            lines.append(f"I couldn't confirm that your role, {eligibility['employee_title']}, includes {software}.")
        lines += [
            f"{software} has {s['active']} active seats, and the limit is {s['limit']}."
            for s in seats if s["software"].lower() == software.lower()
        ]
    if lines and not any(map(was_filed, messages)):
        lines.append("\nIf you still need it, please talk to your manager.")
    return "\n".join(lines)


def build_graph(model: BaseChatModel, tools: list[BaseTool], checkpointer=None):
    by_name = {tool.name: tool for tool in tools}
    specialists = {
        name: create_agent(model, [by_name[t] for t in spec.tools], system_prompt=spec.prompt, name=name)
        for name, spec in WORKER_SPECS.items()
    }

    planner = model.with_structured_output(plan_schema())
    plan_prompt = PLAN_PROMPT + "\n".join(f"- {name}: {spec.description}" for name, spec in WORKER_SPECS.items())

    async def plan(state: SupervisorState) -> dict:
        choice = await planner.ainvoke([SystemMessage(plan_prompt), HumanMessage(state["request"])])
        team = list(dict.fromkeys(choice.workers))
        trace("plan", f"team: {', '.join(team) or 'nobody'}")
        return {"team": team, "dispatched_at": time.time()}

    def dispatch(state: SupervisorState) -> list[Send] | str:
        if not state["team"]:
            return "answer_directly"
        trace("dispatch", f"{len(state['team'])} in parallel")
        return [Send("worker", {"name": name, "request": state["request"]}) for name in state["team"]]

    async def answer_directly(state: SupervisorState) -> dict:
        question = HumanMessage(state["request"])
        reply = await model.ainvoke([SystemMessage(SMALL_TALK_PROMPT), question])
        trace("answer_directly", "answered")
        return {"messages": [question, reply]}

    async def worker(task: WorkerInput) -> dict:
        name = task["name"]
        trace(name, "started")
        started = time.perf_counter()
        # A callback also counts the calls of a specialist that fails halfway and returns no messages.
        with get_usage_metadata_callback() as usage:
            try:
                result = await specialists[name].ainvoke(
                    {"messages": [HumanMessage(task["request"])]},
                    {"recursion_limit": SPECIALIST_RECURSION_LIMIT},
                )
                summary = result["messages"][-1].text.strip()
                if not summary:
                    raise ValueError("the specialist returned an empty report")
                finding: Finding = {"agent": name, "summary": summary}
                trace(name, f"reported: {summary}")
            except Exception as exc:  # one failed specialist must not take down the whole superstep
                finding = {"agent": name, "error": f"{type(exc).__name__}: {exc}"}
                trace(name, f"failed: {finding['error']}")
        finding["seconds"] = time.perf_counter() - started
        finding["tokens"] = sum(u["total_tokens"] for u in usage.usage_metadata.values())
        return {"findings": [finding]}

    role_checker = model.with_structured_output(RoleCheck)

    async def check_role(state: SupervisorState) -> dict:
        measured = {"parallel_seconds": time.time() - state["dispatched_at"]}  # every specialist has reported
        if not {"records", "policy"} <= set(state["team"]):
            return measured
        reports = {f["agent"]: f["summary"] for f in state["findings"] if "summary" in f}
        records, policy = reports.get("records", ""), reports.get("policy", "")
        check = RoleCheck(employee_titles=[], policy_titles=[], seats=[])
        if records and policy:
            prompt = f"Request: {state['request']}\n\n[records] {records}\n\n[policy] {policy}"
            try:
                check = await role_checker.ainvoke([SystemMessage(ROLE_PROMPT), HumanMessage(prompt)])
            except Exception as exc:  # a failed check means "not confirmed", it must not stop the answer
                trace("check_role", f"failed: {type(exc).__name__}: {exc}")
        eligibility = compare_titles(check, records, policy)
        trace("check_role", format_eligibility(eligibility))
        return {
            **measured,
            "eligibility": eligibility,
            "seats": check_seats(check.seats, records),
            "ambiguous": len(check.employee_titles) > 1,
        }

    decider = model.bind_tools([by_name[WRITE_TOOL]])

    async def decide(state: SupervisorState) -> dict:
        history = state.get("messages", [])
        if history:  # the approver decided, so no model call is needed
            trace("decide", "answered")
            return {"messages": [AIMessage(format_outcome(history, state.get("eligibility"), state.get("seats", [])))]}
        evidence = format_evidence(state.get("findings", []))
        if "eligibility" in state:
            evidence += "\n" + format_eligibility(state["eligibility"])
        question = HumanMessage(f"Request: {state['request']}\n\nEvidence:\n{evidence}")
        # The prompt alone didn't always stop it from filing for one of two people with the same name.
        caller = model if state.get("ambiguous") else decider
        reply = await caller.ainvoke([SystemMessage(DECIDE_PROMPT), question])
        trace("decide", "asks to file a request" if reply.tool_calls else "answered")
        return {"messages": [question, reply]}

    def after_decide(state: SupervisorState) -> str:
        return "review" if state["messages"][-1].tool_calls else END

    # On resume this node runs again from its first line, so it must not call a model or change anything.
    def review(state: SupervisorState) -> Command[Literal["act", "decide"]]:
        # No check result means that nobody confirmed the role, so the approver must see the warning.
        eligibility = state.get("eligibility") or Eligibility(confirmed=False, employee_title="", policy_titles=[])
        proposal = state["messages"][-1]
        calls, allowed, denials = [], [], []
        for call in proposal.tool_calls:
            if call["name"] != WRITE_TOOL:
                calls.append(call)
                allowed.append(call)
                continue
            decision = interrupt({
                "question": "Approve this access request?",
                "request": call["args"],
                "eligibility": eligibility,
                "evidence": state.get("findings", []),
            })
            action = decision.get("action")
            justification = decision.get("business_justification", "").strip()
            if action == "edit" and justification:
                call = {**call, "args": {**call["args"], "business_justification": justification}}
                action = "approve"
            calls.append(call)
            if action == "approve":
                allowed.append(call)
            elif action == "reject":
                reason = decision.get("reason", "").strip() or "no reason given"
                # Every tool call needs a result, or the next model call rejects the conversation.
                denials.append(ToolMessage(f"{DENIED}{reason}", tool_call_id=call["id"]))
            else:
                raise ValueError(f"unknown decision: {decision!r}")
        trace("review", f"{len(allowed)} approved, {len(denials)} rejected")
        # Same message ID, so add_messages replaces the proposal and decide sees what was really filed.
        edited = [proposal.model_copy(update={"tool_calls": calls})] if calls != proposal.tool_calls else []
        # Only the approved calls are sent, because on the full state ToolNode would run them all.
        return Command(update={"messages": [*edited, *denials]}, goto=Send("act", allowed) if allowed else "decide")

    graph = StateGraph(SupervisorState)
    graph.add_node("plan", plan)
    graph.add_node("answer_directly", answer_directly)
    graph.add_node("worker", worker)
    graph.add_node("check_role", check_role)
    graph.add_node("decide", decide)
    graph.add_node("review", review)
    # A failed call becomes a message, so decide can tell the employee instead of the run crashing.
    graph.add_node("act", ToolNode([by_name[WRITE_TOOL]], handle_tool_errors=True))
    graph.add_edge(START, "plan")
    graph.add_conditional_edges("plan", dispatch, ["worker", "answer_directly"])
    graph.add_edge("answer_directly", END)
    graph.add_edge("worker", "check_role")
    graph.add_edge("check_role", "decide")
    graph.add_conditional_edges("decide", after_decide, ["review", END])
    graph.add_edge("act", "decide")
    return graph.compile(checkpointer=checkpointer)


def format_proposal(proposal: dict) -> str:
    request, eligibility = proposal["request"], proposal["eligibility"]
    reports = {f["agent"]: f.get("summary") or f"FAILED: {f['error']}" for f in proposal["evidence"]}
    named = ", ".join(eligibility["policy_titles"]) or "no job title"
    rows = {
        "Employee": f"{request['employee_id']}, {eligibility['employee_title'] or 'job title unknown'}",
        "Software": request["software"],
        "Eligibility": (
            "confirmed, a policy names this job title" if eligibility["confirmed"]
            else f"NOT CONFIRMED. The policies name {named} for this software."
        ),
        "Records": reports.get("records", "not checked"),
        "Policy": reports.get("policy", "not checked"),
        "Justification": request["business_justification"],
    }
    lines = [
        textwrap.fill(" ".join(text.split()), 100, initial_indent=f"  {label + ':':<15}", subsequent_indent=" " * 17)
        for label, text in rows.items()
    ]
    return "\n".join([proposal["question"], *lines])


def ask_approval(proposal: dict) -> dict[str, str]:
    print(f"\n{format_proposal(proposal)}\n")
    while True:
        answer = input("[a]pprove, [r]eject or [e]dit the justification: ").strip().lower()
        if answer in ("a", "approve"):
            return {"action": "approve"}
        if answer in ("r", "reject"):
            return {"action": "reject", "reason": input("Reason for the employee: ")}
        if answer in ("e", "edit"):
            justification = input("New justification (this also approves; leave empty to go back): ").strip()
            if justification:
                return {"action": "edit", "business_justification": justification}


def format_metrics(findings: list[Finding], parallel_seconds: float) -> str:
    lines = [f"{'Specialist':<12}{'time':>8}{'tokens':>10}"]
    for f in findings:
        failed = "  failed" if "error" in f else ""
        lines.append(f"{f['agent']:<12}{f['seconds']:>7.1f}s{f['tokens']:>10,}{failed}")
    seconds = [f["seconds"] for f in findings]
    lines.append(f"Parallel step: {parallel_seconds:.1f}s (slowest: {max(seconds):.1f}s, one after another: {sum(seconds):.1f}s)")
    lines.append(f"Specialists' tokens: {sum(f['tokens'] for f in findings):,}")
    return "\n".join(lines)


class CostCounter(BaseCallbackHandler):
    """Counts every model call of a run, also those of nested agents."""

    def __init__(self) -> None:
        self.calls = 0
        self.tokens = 0

    def on_llm_end(self, response, **kwargs) -> None:
        self.calls += 1
        usage = getattr(response.generations[0][0].message, "usage_metadata", None)
        self.tokens += usage["total_tokens"] if usage else 0


@dataclass
class Cost:
    seconds: float
    tokens: int
    calls: int


async def measure(runnable, inputs: dict, config: dict | None = None) -> tuple[dict, Cost]:
    counter = CostCounter()
    started = time.perf_counter()
    result = await runnable.ainvoke(inputs, {**(config or {}), "callbacks": [counter]})
    return result, Cost(time.perf_counter() - started, counter.tokens, counter.calls)


async def run_team(model: BaseChatModel, tools: list[BaseTool], request: str) -> tuple[str, Cost]:
    """Runs until the answer or the approval question. Nobody answers it, so nothing is ever filed."""
    graph = build_graph(model, tools, InMemorySaver())
    result, cost = await measure(graph, {"request": request}, {"configurable": {"thread_id": "compare"}})
    if result.get("__interrupt__"):
        return format_proposal(result["__interrupt__"][0].value), cost
    return result["messages"][-1].text, cost


async def run_single_agent(model: BaseChatModel, tools: list[BaseTool], request: str) -> tuple[str, Cost]:
    by_name = {tool.name: tool for tool in tools}
    read_tools = [by_name[name] for spec in WORKER_SPECS.values() for name in spec.tools]
    agent = create_agent(model, read_tools, system_prompt=SINGLE_AGENT_PROMPT)
    result, cost = await measure(agent, {"messages": [HumanMessage(request)]})
    return result["messages"][-1].text, cost


def format_comparison(team: Cost, single: Cost) -> str:
    rows = [
        ("", "team", "one agent"),
        ("time", f"{team.seconds:.1f}s", f"{single.seconds:.1f}s"),
        ("tokens", f"{team.tokens:,}", f"{single.tokens:,}"),
        ("model calls", str(team.calls), str(single.calls)),
    ]
    return "\n".join(f"{label:<12}{a:>10}{b:>12}" for label, a, b in rows)


async def compare(request: str) -> None:
    config = load_config()
    tools = await load_tools(config["MCP_SERVER_URL"])
    model = get_model(config)
    # One after the other, because running both at once would distort the times.
    team_answer, team = await run_team(model, tools, request)
    single_answer, single = await run_single_agent(model, tools, request)
    print(f"\n=== Team (nothing is filed)\n{team_answer}")
    print(f"\n=== One agent\n{single_answer}")
    print(f"\n{format_comparison(team, single)}")


async def run(request: str, resume_id: str | None = None) -> None:
    config = load_config()
    tools = await load_tools(config["MCP_SERVER_URL"])
    thread_id = resume_id or f"case-{datetime.now():%Y%m%d-%H%M%S}"
    thread = {"configurable": {"thread_id": thread_id}}
    async with AsyncSqliteSaver.from_conn_string(str(CHECKPOINT_DB)) as saver:
        graph = build_graph(get_model(config), tools, saver)
        if resume_id:
            saved = await graph.aget_state(thread)
            if not saved.values:
                raise SystemExit(f"No run found with the ID {resume_id}.")
            if not saved.interrupts:
                raise SystemExit(f"{resume_id} isn't waiting for approval. It was already decided, or it never paused.")
            pending = saved.interrupts
        else:
            result = await graph.ainvoke({"request": request}, thread)
            pending = result.get("__interrupt__")
        while pending:
            print(f"\nPaused as {thread_id}. To decide later, close this and run: python supervisor.py --resume {thread_id}")
            try:
                decision = ask_approval(pending[0].value)
            except EOFError:  # no terminal to ask in
                print("\nNo decision yet. The request is still waiting.")
                return
            result = await graph.ainvoke(Command(resume=decision), thread)
            pending = result.get("__interrupt__")
    print(f"\n{result['messages'][-1].text}")
    if "parallel_seconds" in result:  # not for small talk, or a run paused before times were saved
        print(f"\n{format_metrics(result['findings'], result['parallel_seconds'])}")


def main() -> None:
    # Windows consoles often default to a legacy code page that can't print model output.
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="NovaOps assistant")
    parser.add_argument("request", nargs="?", help="the employee's request (default: the Webex case)")
    parser.add_argument("--resume", metavar="ID", help="decide on a paused request, by the ID printed when it paused")
    parser.add_argument("--compare", action="store_true", help="run the team and a single agent, without filing anything")
    args = parser.parse_args()
    if args.resume and (args.request or args.compare):
        parser.error("--resume can't be used with a request or --compare")
    request = args.request or DEFAULT_REQUEST
    try:
        asyncio.run(compare(request) if args.compare else run(request, args.resume))
    except KeyboardInterrupt:
        raise SystemExit("\nStopped. If a request was paused, it is still waiting.") from None


if __name__ == "__main__":
    main()
