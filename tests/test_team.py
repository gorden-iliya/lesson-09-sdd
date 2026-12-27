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
    model = scripted("hello", team=[])
    result = await supervisor.build_graph(model, fake_tools()).ainvoke(REQUEST)
    assert not result.get("findings")
    assert result["messages"][-1].text == "hello"
    assert [prompt[0].text for prompt in model.prompts] == [supervisor.SMALL_TALK_PROMPT]
    assert model.offered_tools == [[]]  # small talk can't file a request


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
