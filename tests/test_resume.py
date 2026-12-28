import re

import pytest
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command

import supervisor
from fakes import fake_tools, scripted, tool_call

ARGS = {"employee_id": "E010", "software": "Webex", "business_justification": "Needs meetings"}
THREAD = {"configurable": {"thread_id": "case-1"}}
APPROVE = Command(resume={"action": "approve"})


def first_run(*replies):
    return scripted(*replies, team=["records"], routes={supervisor.WORKER_SPECS["records"].prompt: ["Rachel, E010"]})


async def test_a_paused_run_survives_a_restart(tmp_path):
    db, filed = str(tmp_path / "checkpoints.db"), []
    async with AsyncSqliteSaver.from_conn_string(db) as saver:
        graph = supervisor.build_graph(first_run(tool_call("create_access_request", **ARGS)), fake_tools(filed), saver)
        await graph.ainvoke({"request": "Webex"}, THREAD)

    after_restart = scripted("42 of 40 seats.")
    async with AsyncSqliteSaver.from_conn_string(db) as saver:
        graph = supervisor.build_graph(after_restart, fake_tools(filed), saver)
        assert filed == []
        result = await graph.ainvoke(APPROVE, THREAD)
    assert filed == [("E010", "Webex", "Needs meetings")]
    assert result["messages"][-1].text.startswith("Request AR005 for Webex is filed.")
    assert len(after_restart.prompts) == 1  # only the final answer: the workers don't run again


async def test_a_restart_between_two_approvals_keeps_the_first(tmp_path):
    db, filed = str(tmp_path / "checkpoints.db"), []
    both = tool_call("create_access_request", "1", **ARGS)
    both.tool_calls.append({"name": "create_access_request", "args": {**ARGS, "software": "Miro"}, "id": "2", "type": "tool_call"})
    async with AsyncSqliteSaver.from_conn_string(db) as saver:
        graph = supervisor.build_graph(first_run(both), fake_tools(filed), saver)
        await graph.ainvoke({"request": "Webex and Miro"}, THREAD)
        await graph.ainvoke(APPROVE, THREAD)

    async with AsyncSqliteSaver.from_conn_string(db) as saver:
        graph = supervisor.build_graph(scripted("done"), fake_tools(filed), saver)
        (pending,) = (await graph.aget_state(THREAD)).interrupts
        assert pending.value["request"]["software"] == "Miro"
        await graph.ainvoke(Command(resume={"action": "reject", "reason": "No"}), THREAD)
    assert [software for _, software, _ in filed] == ["Webex"]


@pytest.fixture
def cli(monkeypatch, tmp_path):
    """Runs the real `run` with a fake model, fake tools and scripted typing. Each call is a new start."""
    filed = []

    async def load_tools(_):
        return fake_tools(filed)

    monkeypatch.setattr(supervisor, "load_config", lambda: {"MCP_SERVER_URL": "unused"})
    monkeypatch.setattr(supervisor, "load_tools", load_tools)
    monkeypatch.setattr(supervisor, "CHECKPOINT_DB", tmp_path / "checkpoints.db")

    async def start(model, typed=(), resume_id=None):
        typed = list(typed)

        def answer(_):
            if not typed:
                raise EOFError
            return typed.pop(0)

        monkeypatch.setattr("builtins.input", answer)
        monkeypatch.setattr(supervisor, "get_model", lambda _: model)
        await supervisor.run("Webex", resume_id)

    start.filed = filed
    return start


async def test_the_printed_id_resumes_the_same_request(cli, capsys):
    await cli(first_run(tool_call("create_access_request", **ARGS)))
    out = capsys.readouterr().out
    assert "still waiting" in out
    assert "Parallel step" not in out
    assert cli.filed == []
    case = re.search(r"--resume (case-\d{8}-\d{6})", out)[1]

    await cli(scripted("42 of 40 seats."), ["a"], case)
    out = capsys.readouterr().out
    assert "Approve this access request?" in out
    assert "Request AR005 for Webex is filed." in out
    assert "Parallel step" in out  # measured before the restart
    assert len(cli.filed) == 1

    with pytest.raises(SystemExit, match="isn't waiting for approval"):
        await cli(scripted(), ["a"], case)
    assert len(cli.filed) == 1


async def test_an_unknown_id_gives_a_clear_message(cli):
    with pytest.raises(SystemExit, match="No run found with the ID case-nope"):
        await cli(scripted(), ["a"], "case-nope")


def test_a_request_and_resume_together_are_refused(monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["supervisor.py", "Webex", "--resume", "case-1"])
    monkeypatch.setattr("sys.stdout.reconfigure", lambda **_: None, raising=False)
    with pytest.raises(SystemExit):
        supervisor.main()
    assert "can't be used with" in capsys.readouterr().err
