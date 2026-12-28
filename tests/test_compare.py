import supervisor
from fakes import fake_tools, scripted, tool_call

ARGS = {"employee_id": "E010", "software": "Webex", "business_justification": "Needs meetings"}


async def test_the_single_agent_holds_the_read_tools_only():
    model = scripted("answer")
    answer, cost = await supervisor.run_single_agent(model, fake_tools(), "Webex")
    assert answer == "answer"
    assert set(model.offered_tools[-1]) == supervisor.EXPECTED_TOOLS - {supervisor.WRITE_TOOL}
    assert cost.calls == 1


async def test_the_team_stops_at_the_approval_and_files_nothing():
    routes = {supervisor.WORKER_SPECS["records"].prompt: ["Rachel, E010"]}
    model = scripted(tool_call("create_access_request", **ARGS), team=["records"], routes=routes)
    filed = []
    answer, _ = await supervisor.run_team(model, fake_tools(filed), "Webex")
    assert "Approve this access request?" in answer
    assert filed == []


async def test_every_model_call_of_the_team_is_counted():
    team = ["records", "policy"]
    routes = {supervisor.WORKER_SPECS[name].prompt: ["report"] for name in team}
    _, cost = await supervisor.run_team(scripted("answer", team=team, routes=routes), fake_tools(), "Webex")
    # The scripted planner and title check aren't model calls, so: two specialists and the answer.
    assert cost.calls == 3
    assert cost.tokens == 200  # the scripted answer reports no tokens


async def test_compare_prints_both_and_files_nothing(monkeypatch, capsys):
    async def load_tools(_):
        return fake_tools()  # raises if the write tool runs

    replies = [tool_call("create_access_request", **ARGS), "single answer"]
    model = scripted(*replies, routes={supervisor.WORKER_SPECS["policy"].prompt: ["report"]})
    monkeypatch.setattr(supervisor, "load_config", lambda: {"MCP_SERVER_URL": "unused"})
    monkeypatch.setattr(supervisor, "load_tools", load_tools)
    monkeypatch.setattr(supervisor, "get_model", lambda _: model)
    await supervisor.compare("Webex")
    out = capsys.readouterr().out
    assert "Approve this access request?" in out
    assert "single answer" in out
    assert "model calls" in out
