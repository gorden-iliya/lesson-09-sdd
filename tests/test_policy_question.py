import ast
import socket
from pathlib import Path

import pytest

import supervisor
from fakes import fake_tools, scripted, tool_call, without_metrics

QUESTION = {"request": "what's the remote work policy?"}


@pytest.fixture(autouse=True)
def only_the_policy_worker(monkeypatch):
    # Parallel workers would compete for the fake model's scripted replies.
    monkeypatch.setattr(supervisor, "WORKER_SPECS", {"policy": supervisor.WORKER_SPECS["policy"]})


async def test_answers_from_the_specialists_report():
    model = scripted(
        tool_call("list_policies", "1"),
        tool_call("get_policy", "2", name="remote_work_policy"),
        "Location changes must be reported to HR.",
        "Tell HR before you move.",
    )
    result = await supervisor.build_graph(model, fake_tools()).ainvoke(QUESTION)

    assert without_metrics(result["findings"]) == [{"agent": "policy", "summary": "Location changes must be reported to HR."}]
    assert result["messages"][-1].text == "Tell HR before you move."
    decide_input = model.prompts[-1][-1].text
    assert QUESTION["request"] in decide_input
    assert "[policy] Location changes must be reported to HR." in decide_input


async def test_specialist_gets_only_its_own_tools_and_prompt():
    model = scripted("report", "answer")
    await supervisor.build_graph(model, fake_tools()).ainvoke(QUESTION)

    assert ["list_policies", "get_policy"] in model.bound_tools
    assert [names for names in model.bound_tools if "create_access_request" in names] == [["create_access_request"]]
    assert model.prompts[0][0].text == supervisor.WORKER_SPECS["policy"].prompt


@pytest.mark.parametrize("rounds, fails", [(3, False), (4, True)])
async def test_specialist_is_limited_to_three_tool_rounds(rounds, fails):
    calls = [tool_call("list_policies", str(i)) for i in range(rounds)]
    # When the limit stops the specialist, its report is never requested, so decide gets the next reply.
    replies = calls + (["answer"] if fails else ["report", "answer"])
    result = await supervisor.build_graph(scripted(*replies), fake_tools()).ainvoke(QUESTION)

    (finding,) = result["findings"]
    assert ("error" in finding) is fails
    assert result["messages"][-1].text == "answer"


async def test_failed_specialist_becomes_an_error_finding():
    model = scripted("not available right now")
    model.fail_first = True
    result = await supervisor.build_graph(model, fake_tools()).ainvoke(QUESTION)

    assert without_metrics(result["findings"]) == [{"agent": "policy", "error": "RuntimeError: throttled"}]
    assert "[policy] FAILED: RuntimeError: throttled" in model.prompts[-1][-1].text
    assert result["messages"][-1].text == "not available right now"


@pytest.fixture
def full_env(monkeypatch):
    monkeypatch.setattr(supervisor, "load_dotenv", lambda *_: None)
    for name in supervisor.REQUIRED_ENV:
        monkeypatch.setenv(name, "x")


def test_config_loads_when_complete(full_env):
    assert set(supervisor.load_config()) == set(supervisor.REQUIRED_ENV)


@pytest.mark.parametrize("name", supervisor.REQUIRED_ENV)
@pytest.mark.parametrize("value", [None, " "])
def test_missing_variable_is_named(full_env, monkeypatch, name, value):
    monkeypatch.delenv(name) if value is None else monkeypatch.setenv(name, value)
    with pytest.raises(SystemExit) as error:
        supervisor.load_config()
    assert f": {name}. " in str(error.value)


async def test_unreachable_server_gives_a_clear_message():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}/mcp"
    with pytest.raises(SystemExit) as error:
        await supervisor.load_tools(url)
    assert str(error.value) == (
        f"MCP server not reachable at {url}. start it with: cd server && python server.py"
    )


@pytest.mark.parametrize("name", sorted(supervisor.EXPECTED_TOOLS))
async def test_missing_tool_is_named(monkeypatch, name):
    async def get_tools(self):
        return [t for t in fake_tools() if t.name != name]

    monkeypatch.setattr(supervisor.MultiServerMCPClient, "get_tools", get_tools)
    with pytest.raises(SystemExit) as error:
        await supervisor.load_tools("http://test/mcp")
    assert str(error.value).endswith(f"is missing tool(s): {name}.")


def test_nothing_is_imported_from_the_server():
    tree = ast.parse(Path(supervisor.__file__).read_text(encoding="utf-8"))
    imported = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    imported |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    assert not imported & {"server", "db", "rag"}
