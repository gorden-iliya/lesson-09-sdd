"""A scripted chat model and stand-ins for the MCP tools, so unit tests never leave the process."""

from typing import Any

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda
from langchain_core.tools import tool
from pydantic import Field


class ScriptedModel(GenericFakeChatModel):
    """GenericFakeChatModel raises NotImplementedError for both methods overridden here."""

    structured: list[Any] = Field(default_factory=list)
    bound_tools: list[list[str]] = Field(default_factory=list)
    prompts: list[list[Any]] = Field(default_factory=list)
    fail_first: bool = False

    def _generate(self, messages, *args, **kwargs):
        self.prompts.append(messages)
        if self.fail_first:
            self.fail_first = False
            raise RuntimeError("throttled")
        return super()._generate(messages, *args, **kwargs)

    def bind_tools(self, tools, **kwargs):
        self.bound_tools.append([t.name for t in tools])
        return self

    def with_structured_output(self, schema, **kwargs):
        return RunnableLambda(lambda _: self.structured.pop(0))


def scripted(*replies) -> ScriptedModel:
    return ScriptedModel(messages=iter(replies))


def tool_call(name: str, call_id: str = "call-1", /, **args) -> AIMessage:
    return AIMessage("", tool_calls=[{"name": name, "args": args, "id": call_id}])


def fake_tools() -> list:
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
        raise AssertionError("the write tool must not run")

    return [
        list_policies, get_policy, search_knowledge_base,
        get_employee, check_software_subscription, create_access_request,
    ]
