"""NovaOps assistant: a supervisor over specialist sub-agents, using the tools of a running MCP server.

Run:
  python supervisor.py                                  # the Webex case
  python supervisor.py "what's the remote work policy?"
"""

import argparse
import asyncio
import operator
import os
import sys
from dataclasses import dataclass
from typing import Annotated, TypedDict

import httpx
from dotenv import find_dotenv, load_dotenv
from langchain.agents import create_agent
from langchain_aws import ChatBedrockConverse
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AnyMessage, HumanMessage, SystemMessage
from langchain_core.tools import BaseTool
from langchain_mcp_adapters.client import MultiServerMCPClient
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.types import Send

DEFAULT_REQUEST = "I'm E010 and Webex says I'm not licensed - can you help?"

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
        description="Company policies: what the rules say and who has to approve something.",
        tools=("list_policies", "get_policy"),
        prompt=(
            "You are the policy specialist of the NovaOps assistant. List the policies, then fetch the "
            "most relevant one. If the request is about access to software, also fetch the access "
            "management policy (who approves access) and the onboarding policy (which roles get which "
            "software). Fetch them all in one turn, at most three policies.\n"
            "Report in 2-3 sentences: name each policy, what it says about the request, and any approval "
            "it requires for this kind of access or request. For a software request, name the job titles "
            "the policies list for that software, or say that they list none.\n"
            "Copy job titles, amounts and conditions exactly as written.\n"
            "Report only what the policy text says. If no policy covers the request, say so.\n"
            "Your report goes to a colleague who decides what to do, not to the employee. Don't give "
            "advice, suggest next steps, diagnose the problem or fill in details the policy doesn't state."
        ),
    ),
}

DECIDE_PROMPT = (
    "You are the decision step of the NovaOps assistant. Answer the employee's request using the "
    "evidence your specialists collected.\n"
    "- every claim comes from the evidence. if the evidence has nothing relevant, say so plainly.\n"
    "- don't state a cause as fact unless the evidence confirms it for this employee or software. "
    "a policy describing what can happen doesn't show that it did happen.\n"
    "- never say that a request exists, is queued or is being handled unless the evidence shows it.\n"
    "- if a specialist failed, say that this information isn't available right now.\n"
    "- you can't file requests or change records, so never say or imply that you did.\n"
    "Write directly to the employee, briefly, and don't mention the specialists or the evidence."
)


class Finding(TypedDict, total=False):
    agent: str
    summary: str
    error: str


class SupervisorState(TypedDict, total=False):
    request: str
    findings: Annotated[list[Finding], operator.add]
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


def format_evidence(findings: list[Finding]) -> str:
    return "\n".join(
        f"[{f['agent']}] {f['summary']}" if "summary" in f else f"[{f['agent']}] FAILED: {f['error']}"
        for f in findings
    )


def build_graph(model: BaseChatModel, tools: list[BaseTool], checkpointer=None):
    by_name = {tool.name: tool for tool in tools}
    specialists = {
        name: create_agent(model, [by_name[t] for t in spec.tools], system_prompt=spec.prompt, name=name)
        for name, spec in WORKER_SPECS.items()
    }

    def dispatch(state: SupervisorState) -> list[Send]:
        team = list(WORKER_SPECS)
        trace("dispatch", ", ".join(team))
        return [Send("worker", {"name": name, "request": state["request"]}) for name in team]

    async def worker(task: WorkerInput) -> dict:
        name = task["name"]
        trace(name, "started")
        try:
            result = await specialists[name].ainvoke(
                {"messages": [HumanMessage(task["request"])]},
                {"recursion_limit": SPECIALIST_RECURSION_LIMIT},
            )
            summary = result["messages"][-1].text.strip()
            if not summary:
                raise ValueError("the specialist returned an empty report")
        except Exception as exc:  # one failed specialist must not take down the whole superstep
            error = f"{type(exc).__name__}: {exc}"
            trace(name, f"failed: {error}")
            return {"findings": [{"agent": name, "error": error}]}
        trace(name, f"reported: {summary}")
        return {"findings": [{"agent": name, "summary": summary}]}

    async def decide(state: SupervisorState) -> dict:
        evidence = format_evidence(state["findings"])
        question = HumanMessage(f"Request: {state['request']}\n\nEvidence:\n{evidence}")
        reply = await model.ainvoke([SystemMessage(DECIDE_PROMPT), question])
        trace("decide", "answered")
        return {"messages": [question, reply]}

    graph = StateGraph(SupervisorState)
    graph.add_node("worker", worker)
    graph.add_node("decide", decide)
    graph.add_conditional_edges(START, dispatch, ["worker"])
    graph.add_edge("worker", "decide")
    graph.add_edge("decide", END)
    return graph.compile(checkpointer=checkpointer)


async def run(request: str) -> None:
    config = load_config()
    tools = await load_tools(config["MCP_SERVER_URL"])
    graph = build_graph(get_model(config), tools)
    result = await graph.ainvoke({"request": request})
    print(f"\n{result['messages'][-1].text}")


def main() -> None:
    # Windows consoles often default to a legacy code page that can't print model output.
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="NovaOps assistant")
    parser.add_argument("request", nargs="?", default=DEFAULT_REQUEST, help="the employee's request")
    asyncio.run(run(parser.parse_args().request))


if __name__ == "__main__":
    main()
