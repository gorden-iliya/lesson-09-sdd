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
    model, graph = start(filed, tool_call("create_access_request", **ARGS))
    await graph.ainvoke(REQUEST, THREAD)
    result = await graph.ainvoke(APPROVE, THREAD)
    assert filed == [("E010", "Webex", "Needs meetings")]
    assert "__interrupt__" not in result
    assert result["messages"][-1].text == "Request AR005 for Webex is filed. Status: pending approval."
    assert len(model.prompts) == 2  # one worker and decide: no model call after the decision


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
    model, graph = start(filed, tool_call("create_access_request", **ARGS), "Talk to your manager.")
    await graph.ainvoke(REQUEST, THREAD)
    result = await graph.ainvoke(REJECT, THREAD)
    assert filed == []
    assert tool_results(result) == {"call-1": "DENIED by approver: No budget"}
    assert model.prompts[-1][0].text == supervisor.DECIDE_PROMPT  # no model call after the rejection
    assert "__interrupt__" not in result
    assert result["messages"][-1].text == (
        "Your request for Webex was not approved, and nothing was filed. Reason: No budget."
        "\n\nIf you still need it, please talk to your manager."
    )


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
    answer = result["messages"][-1].text
    assert answer.count("is filed") == len(software)
    assert answer.count("not approved") == 2 - len(software)


@pytest.mark.parametrize("typed, decision", [
    (["a"], {"action": "approve"}),
    (["r", "No budget"], {"action": "reject", "reason": "No budget"}),
    (["", "yes", "Reject", "No budget"], {"action": "reject", "reason": "No budget"}),
    (["e", " Customer calls "], {"action": "edit", "business_justification": "Customer calls"}),
    (["e", "  ", "a"], {"action": "approve"}),
])
def test_the_cli_asks_again_until_the_answer_is_clear(monkeypatch, typed, decision):
    monkeypatch.setattr("builtins.input", lambda _: typed.pop(0))
    assert supervisor.ask_approval(proposal()) == decision


def proposal(confirmed=False, evidence=()):
    eligibility = {"confirmed": confirmed, "employee_title": "Specialist", "policy_titles": ["Managers"]}
    return {"question": "Approve?", "request": ARGS, "eligibility": eligibility, "evidence": list(evidence)}


async def test_the_approver_gets_the_evidence_and_the_eligibility_result():
    specs = supervisor.WORKER_SPECS
    routes = {specs["records"].prompt: ["Rachel, Specialist"], specs["policy"].prompt: ["Managers get Webex"]}
    titles = (["Specialist"], ["Managers"])
    model = scripted(tool_call("create_access_request", **ARGS), "done", team=["records", "policy"], titles=titles, routes=routes)
    graph = supervisor.build_graph(model, fake_tools([]), InMemorySaver())
    result = await graph.ainvoke(REQUEST, THREAD)
    shown = result["__interrupt__"][0].value
    assert shown["eligibility"] == {"confirmed": False, "employee_title": "Specialist", "policy_titles": ["Managers"]}
    assert {f["agent"]: f["summary"] for f in shown["evidence"]} == {"records": "Rachel, Specialist", "policy": "Managers get Webex"}

    calls = len(model.prompts)
    await graph.ainvoke(APPROVE, THREAD)
    assert len(model.prompts) == calls  # resuming repeats no model call
    assert model.structured == []


async def test_without_a_check_the_approver_is_warned():
    _, graph = start([], tool_call("create_access_request", **ARGS))
    result = await graph.ainvoke(REQUEST, THREAD)
    assert result["__interrupt__"][0].value["eligibility"]["confirmed"] is False


def test_the_approver_sees_everything_needed_to_decide():
    evidence = [{"agent": "records", "summary": "42 active seats, limit 40"}, {"agent": "policy", "summary": "Managers\nget it"}]
    text = supervisor.format_proposal(proposal(evidence=evidence))
    for part in ("E010, Specialist", "Webex", "NOT CONFIRMED", "42 active seats, limit 40", "Managers get it", "Needs meetings"):
        assert part in text


def test_a_confirmed_role_shows_no_warning():
    text = supervisor.format_proposal(proposal(confirmed=True))
    assert "NOT CONFIRMED" not in text
    assert "confirmed, a policy names this job title" in text


def test_a_failed_or_missing_report_is_shown_as_such():
    text = supervisor.format_proposal(proposal(evidence=[{"agent": "records", "error": "throttled"}]))
    assert "FAILED: throttled" in text
    assert "not checked" in text


EDIT = Command(resume={"action": "edit", "business_justification": "Customer calls"})


async def test_an_edit_files_once_with_the_new_justification():
    filed = []
    model, graph = start(filed, tool_call("create_access_request", **ARGS), "42 of 40 seats.")
    paused = await graph.ainvoke(REQUEST, THREAD)
    result = await graph.ainvoke(EDIT, THREAD)
    assert filed == [("E010", "Webex", "Customer calls")]

    proposals = [m for m in result["messages"] if getattr(m, "tool_calls", None)]
    assert [m.id for m in proposals] == [paused["messages"][-1].id]  # replaced, not added
    assert proposals[0].tool_calls[0]["args"] == {**ARGS, "business_justification": "Customer calls"}


async def test_editing_one_request_leaves_the_other_alone():
    filed = []
    both = tool_call("create_access_request", "1", **ARGS)
    both.tool_calls.append({"name": "create_access_request", "args": {**ARGS, "software": "Miro"}, "id": "2", "type": "tool_call"})
    _, graph = start(filed, both, "done")
    await graph.ainvoke(REQUEST, THREAD)
    await graph.ainvoke(EDIT, THREAD)
    result = await graph.ainvoke(REJECT, THREAD)
    assert filed == [("E010", "Webex", "Customer calls")]
    assert set(tool_results(result)) == {"1", "2"}


async def test_an_empty_edit_files_nothing():
    filed = []
    _, graph = start(filed, tool_call("create_access_request", **ARGS))
    await graph.ainvoke(REQUEST, THREAD)
    with pytest.raises(ValueError, match="unknown decision"):
        await graph.ainvoke(Command(resume={"action": "edit", "business_justification": " "}), THREAD)
    assert filed == []


async def test_an_unknown_decision_files_nothing():
    filed = []
    _, graph = start(filed, tool_call("create_access_request", **ARGS))
    await graph.ainvoke(REQUEST, THREAD)
    with pytest.raises(ValueError, match="unknown decision"):
        await graph.ainvoke(Command(resume={"action": "aprove"}), THREAD)
    assert filed == []


async def test_a_failed_write_reaches_decide_as_a_message():
    _, graph = start(None, tool_call("create_access_request", **ARGS), "Talk to your manager.")
    await graph.ainvoke(REQUEST, THREAD)
    result = await graph.ainvoke(APPROVE, THREAD)
    (message,) = [m for m in result["messages"] if isinstance(m, ToolMessage)]
    assert message.status == "error"
    assert "couldn't be filed" in result["messages"][-1].text
    assert "is filed" not in result["messages"][-1].text


@pytest.mark.parametrize("titles, can_file", [(["Engineer"], True), (["Engineer", "Analyst"], False)])
async def test_the_write_tool_is_offered_only_for_one_person(titles, can_file):
    specs = supervisor.WORKER_SPECS
    routes = {specs["records"].prompt: ["Engineer, Analyst"], specs["policy"].prompt: ["a policy"]}
    model = scripted("answer", team=["records", "policy"], titles=(titles, []), routes=routes)
    await supervisor.build_graph(model, fake_tools(), InMemorySaver()).ainvoke(REQUEST, THREAD)
    assert model.offered_tools[-1] == (["create_access_request"] if can_file else [])


@pytest.mark.parametrize("confirmed, title, warned", [
    (False, "Specialist", True), (True, "Manager", False), (False, "", False),
])
async def test_the_role_warning_never_depends_on_the_model(confirmed, title, warned):
    messages = [tool_call("create_access_request", **ARGS), ToolMessage('{"request_id": "AR005"}', tool_call_id="call-1")]
    eligibility = {"confirmed": confirmed, "employee_title": title, "policy_titles": []}
    text = supervisor.format_outcome(messages, eligibility, [])
    assert text.startswith("Request AR005 for Webex is filed.")
    assert ("couldn't confirm that your role, Specialist" in text) is warned


@pytest.mark.parametrize("copied, shown", [
    ([("webex", 42, 40), ("Miro", 21, 25)], "Webex has 42 active seats, and the limit is 40."),
    ([("Webex", 41, 40)], None),  # not in the report
    ([], None),
])
async def test_the_answer_gives_the_seats_of_the_requested_software_only(copied, shown):
    specs = supervisor.WORKER_SPECS
    routes = {specs["records"].prompt: ["Webex: 42 of 40 seats. Miro: 21 of 25."], specs["policy"].prompt: ["none"]}
    seats = [{"software": name, "active": active, "limit": limit} for name, active, limit in copied]
    model = scripted(tool_call("create_access_request", **ARGS), team=["records", "policy"], seats=seats, routes=routes)
    graph = supervisor.build_graph(model, fake_tools([]), InMemorySaver())
    await graph.ainvoke(REQUEST, THREAD)
    answer = (await graph.ainvoke(APPROVE, THREAD))["messages"][-1].text
    assert answer.split("\n")[1:] == ([shown] if shown else [])
