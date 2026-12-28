"""A scripted chat model and stand-ins for the MCP tools, so unit tests never leave the process."""

import asyncio
from typing import Any

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import RunnableLambda
from langchain_core.tools import tool
from pydantic import Field


USAGE = {"input_tokens": 90, "output_tokens": 10, "total_tokens": 100}


class ScriptedModel(GenericFakeChatModel):
    """GenericFakeChatModel raises NotImplementedError for both methods overridden here."""

    structured: list[Any] = Field(default_factory=list)
    bound_tools: list[list[str]] = Field(default_factory=list)
    prompts: list[list[Any]] = Field(default_factory=list)
    offered_tools: list[list[str]] = Field(default_factory=list)  # per call, in the order of `prompts`
    fail_first: bool = False
    # Replies by system prompt. Specialists run at once, so a shared script would be a race between them.
    routes: dict[str, list[Any]] = Field(default_factory=dict)
    route_delay: float = 0

    def _generate(self, messages, *args, **kwargs):
        self.prompts.append(messages)
        self.offered_tools.append(kwargs.get("tool_names", []))
        if self.fail_first:
            self.fail_first = False
            raise RuntimeError("throttled")
        replies = self.routes.get(messages[0].text)
        if replies is None:
            return super()._generate(messages, *args, **kwargs)
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        message = AIMessage(reply, usage_metadata=USAGE, response_metadata={"model_name": "fake"})
        return ChatResult(generations=[ChatGeneration(message=message)])

    async def _agenerate(self, messages, *args, **kwargs):
        if messages[0].text in self.routes:
            await asyncio.sleep(self.route_delay)
        return self._generate(messages, *args, **kwargs)

    def bind_tools(self, tools, **kwargs):
        names = [t.name for t in tools]
        self.bound_tools.append(names)
        return self.bind(tool_names=names)

    def with_structured_output(self, schema, **kwargs):
        return RunnableLambda(lambda _: schema(**self.structured.pop(0)))


def scripted(*replies, team=("policy",), titles=([], []), seats=(), **fields) -> ScriptedModel:
    structured = [{"workers": list(team)}, {"employee_titles": titles[0], "policy_titles": titles[1], "seats": list(seats)}]
    return ScriptedModel(messages=iter(replies), structured=structured, **fields)


def tool_call(name: str, call_id: str = "call-1", /, **args) -> AIMessage:
    return AIMessage("", tool_calls=[{"name": name, "args": args, "id": call_id}])


def without_metrics(findings: list[dict]) -> list[dict]:
    return [{k: v for k, v in f.items() if k not in ("seconds", "tokens")} for f in findings]


def fake_tools(filed: list | None = None) -> list:
    """Without a `filed` list to record into, the write tool must not run."""
    @tool
    def list_policies() -> list[str]:
        """List policies."""
        return ["remote_work_policy"]

    @tool
    def get_policy(name: str) -> str:
        """Get a policy."""
        return "Location changes must be reported to HR."

    @tool
    def search_knowledge_base(query: str) -> list[dict]:
        """Search the KB."""
        return []

    @tool
    def get_employee(query: str) -> list[dict]:
        """Find employees."""
        return []

    @tool
    def check_software_subscription(software: str) -> list[dict]:
        """Check seats."""
        return []

    @tool
    def create_access_request(employee_id: str, software: str, business_justification: str) -> dict:
        """File a request."""
        if filed is None:
            raise AssertionError("the write tool must not run")
        filed.append((employee_id, software, business_justification))
        return {"request_id": "AR005", "status": "pending_approval"}

    return [
        list_policies, get_policy, search_knowledge_base,
        get_employee, check_software_subscription, create_access_request,
    ]
