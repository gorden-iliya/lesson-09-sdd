import pytest
from langchain_core.messages import ToolMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

import supervisor
from fakes import fake_tools, scripted, tool_call

REQUEST = {"request": "I'm E010 and Webex says I'm not licensed"}
ARGS = {"employee_id": "E010", "software": "Webex", "business_justification": "Needs meetings"}
THREAD = {"configurable": {"thread_id": "test"}}
APPROVE = Command(resume={"action": "approve"})


def start(filed, *replies):
    model = scripted(*replies, team=["records"], routes={supervisor.WORKER_SPECS["records"].prompt: ["Rachel, E010"]})
    return model, supervisor.build_graph(model, fake_tools(filed), InMemorySaver())


async def test_the_run_pauses_before_the_write():
    filed = []
    _, graph = start(filed, tool_call("create_access_request", **ARGS))
    result = await graph.ainvoke(REQUEST, THREAD)
    (pause,) = result["__interrupt__"]
    assert pause.value["request"] == ARGS
    assert filed == []


async def test_approval_files_once_and_the_employee_gets_an_answer():
    filed = []
    model, graph = start(filed, tool_call("create_access_request", **ARGS), "AR005 is pending approval.")
    await graph.ainvoke(REQUEST, THREAD)
    result = await graph.ainvoke(APPROVE, THREAD)
    assert filed == [("E010", "Webex", "Needs meetings")]
    assert "__interrupt__" not in result
    assert result["messages"][-1].text == "AR005 is pending approval."
    assert "pending_approval" in model.prompts[-1][-1].text  # decide saw the result
    assert len(model.prompts) == 3  # one worker, decide twice: resuming repeats no model call


async def test_an_answer_without_a_request_never_pauses():
    _, graph = start(None, "answer")
    result = await graph.ainvoke(REQUEST, THREAD)
    assert "__interrupt__" not in result
    assert result["messages"][-1].text == "answer"


async def test_every_request_needs_its_own_approval():
    filed = []
    both = tool_call("create_access_request", "1", **ARGS)
    both.tool_calls.append({"name": "create_access_request", "args": {**ARGS, "software": "Miro"}, "id": "2", "type": "tool_call"})
    _, graph = start(filed, both, "done")
    await graph.ainvoke(REQUEST, THREAD)
    second = await graph.ainvoke(APPROVE, THREAD)
    assert second["__interrupt__"][0].value["request"]["software"] == "Miro"
    assert filed == []
    await graph.ainvoke(APPROVE, THREAD)
    assert sorted(software for _, software, _ in filed) == ["Miro", "Webex"]


async def test_an_unknown_decision_files_nothing():
    filed = []
    _, graph = start(filed, tool_call("create_access_request", **ARGS))
    await graph.ainvoke(REQUEST, THREAD)
    with pytest.raises(ValueError, match="unknown decision"):
        await graph.ainvoke(Command(resume={"action": "aprove"}), THREAD)
    assert filed == []


async def test_a_failed_write_reaches_decide_as_a_message():
    _, graph = start(None, tool_call("create_access_request", **ARGS), "No request was filed.")
    await graph.ainvoke(REQUEST, THREAD)
    result = await graph.ainvoke(APPROVE, THREAD)
    (message,) = [m for m in result["messages"] if isinstance(m, ToolMessage)]
    assert message.status == "error"
    assert result["messages"][-1].text == "No request was filed."


@pytest.mark.parametrize("titles, can_file", [(["Engineer"], True), (["Engineer", "Analyst"], False)])
async def test_the_write_tool_is_offered_only_for_one_person(titles, can_file):
    specs = supervisor.WORKER_SPECS
    routes = {specs["records"].prompt: ["Engineer, Analyst"], specs["policy"].prompt: ["a policy"]}
    model = scripted("answer", team=["records", "policy"], titles=(titles, []), routes=routes)
    await supervisor.build_graph(model, fake_tools(), InMemorySaver()).ainvoke(REQUEST, THREAD)
    assert model.offered_tools[-1] == (["create_access_request"] if can_file else [])
