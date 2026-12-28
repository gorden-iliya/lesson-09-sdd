"""Starts the real MCP server and checks its tools. Skip with: pytest -m "not integration"."""

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

import pytest

import supervisor

pytestmark = pytest.mark.integration

SERVER_DIR = Path(supervisor.__file__).resolve().parent / "server"
START_TIMEOUT = 60


def is_open(address) -> bool:
    with socket.socket() as probe:
        probe.settimeout(1)
        return probe.connect_ex(address) == 0


def wait_until_ready(server, address, log):
    deadline = time.monotonic() + START_TIMEOUT
    while time.monotonic() < deadline:
        if server.poll() is not None:
            pytest.fail(f"the server stopped while starting:\n{log.read_text('utf-8', 'replace')[-2000:]}", pytrace=False)
        if is_open(address):
            return
        time.sleep(0.2)
    pytest.fail(f"the server didn't answer within {START_TIMEOUT} seconds", pytrace=False)


@pytest.fixture(scope="module")
def server_url(tmp_path_factory):
    url = supervisor.load_config()["MCP_SERVER_URL"]
    address = (urlsplit(url).hostname, urlsplit(url).port)
    if is_open(address):
        pytest.fail(f"port {address[1]} is already in use. Stop your own server first, then run the tests again.", pytrace=False)
    log = tmp_path_factory.mktemp("server") / "server.log"
    # The server prints an arrow, which fails on Windows when the output goes to a file without UTF-8.
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    with log.open("wb") as output:
        server = subprocess.Popen([sys.executable, "server.py"], cwd=SERVER_DIR, env=env, stdout=output, stderr=output)
        try:
            wait_until_ready(server, address, log)
            yield url
        finally:
            server.terminate()
            try:
                server.wait(10)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()


@pytest.fixture
async def tools(server_url):
    return {tool.name: tool for tool in await supervisor.load_tools(server_url)}


async def call(tool, **args) -> list[dict]:
    """The adapter returns one text block per row."""
    return [json.loads(block["text"]) for block in await tool.ainvoke(args)]


async def test_the_server_offers_exactly_the_expected_tools(tools):
    assert set(tools) == supervisor.EXPECTED_TOOLS


async def test_two_employees_are_called_daniel(tools):
    assert {row["employee_id"] for row in await call(tools["get_employee"], query="Daniel")} == {"E002", "E017"}


async def test_webex_is_over_its_seat_limit(tools):
    (webex,) = await call(tools["check_software_subscription"], software="Webex")
    assert (webex["seat_limit"], webex["active_seats"], webex["over_limit"]) == (40, 42, True)
