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
REJECT = Command(resume={"action": "reject", "reason": "No budget"})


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


def tool_results(result):
    return {m.tool_call_id: m.text for m in result["messages"] if isinstance(m, ToolMessage)}


async def test_a_rejection_files_nothing_and_the_employee_gets_an_answer():
    filed = []
    model, graph = start(filed, tool_call("create_access_request", **ARGS), "Not approved: No budget.")
    await graph.ainvoke(REQUEST, THREAD)
    result = await graph.ainvoke(REJECT, THREAD)
    assert filed == []
    assert tool_results(result) == {"call-1": "DENIED by approver: No budget"}
    assert "DENIED by approver: No budget" in model.prompts[-1][-1].text  # decide saw the reason
    assert "__interrupt__" not in result
    assert result["messages"][-1].text == "Not approved: No budget."


@pytest.mark.parametrize("decision", [{"action": "reject"}, {"action": "reject", "reason": "  "}])
async def test_a_rejection_without_a_reason_says_so(decision):
    _, graph = start([], tool_call("create_access_request", **ARGS), "answer")
    await graph.ainvoke(REQUEST, THREAD)
    result = await graph.ainvoke(Command(resume=decision), THREAD)
    assert tool_results(result) == {"call-1": "DENIED by approver: no reason given"}


@pytest.mark.parametrize("first, second, software", [
    (APPROVE, REJECT, ["Webex"]), (REJECT, APPROVE, ["Miro"]), (REJECT, REJECT, []),
])
async def test_only_the_approved_one_of_two_requests_is_filed(first, second, software):
    filed = []
    both = tool_call("create_access_request", "1", **ARGS)
    both.tool_calls.append({"name": "create_access_request", "args": {**ARGS, "software": "Miro"}, "id": "2", "type": "tool_call"})
    _, graph = start(filed, both, "done")
    await graph.ainvoke(REQUEST, THREAD)
    await graph.ainvoke(first, THREAD)
    result = await graph.ainvoke(second, THREAD)
    assert [name for _, name, _ in filed] == software
    assert set(tool_results(result)) == {"1", "2"}  # every call got a result
    assert result["messages"][-1].text == "done"


@pytest.mark.parametrize("typed, decision", [
    (["a"], {"action": "approve"}),
    (["r", "No budget"], {"action": "reject", "reason": "No budget"}),
    (["", "yes", "Reject", "No budget"], {"action": "reject", "reason": "No budget"}),
])
def test_the_cli_asks_again_until_the_answer_is_clear(monkeypatch, typed, decision):
    monkeypatch.setattr("builtins.input", lambda _: typed.pop(0))
    assert supervisor.ask_approval({"question": "Approve?", "request": ARGS}) == decision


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
