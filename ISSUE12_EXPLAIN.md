# Issue #12, step by step

A log of building [issue #12](https://github.com/gorden-iliya/lesson-09-sdd/issues/12) (test against the real MCP server): what was built, why, and how it was tested.

```
pytest                        # everything; port 9876 must be free, and .env is needed
pytest -m "not integration"   # only the unit tests; no server and no .env needed
```

## The pieces (`tests/test_server.py`)

| Piece | What it does | Why |
|---|---|---|
| `server_url` fixture | Starts `server.py`, waits until it answers, and stops it | One command, and no server that you forgot to start |
| Port check | Fails with a clear message if the port is in use | It must not test, or stop, somebody else's server |
| `finally` | Stops the server even if a test fails | No program is left running |
| Server output in a file | Shown if the server crashes while starting | You see the real error |
| `integration` marker | Lets you skip these tests | The unit tests stay free and need nothing |

## The 3 tests

- The server offers exactly the six expected tools.
- `get_employee("Daniel")` returns E002 and E017.
- `check_software_subscription("Webex")` returns 40 seats, 42 active, over the limit.

## How the fixture was tested

On a copy, with a temporary copy of the server on port 9877:

| Case | Result |
|---|---|
| All tests | 94 passed, and the server stopped afterwards |
| Port already in use | A clear message, and the other server kept running |
| A test fails on purpose | The server is still stopped |
| The server crashes while starting | The message shows the server's own error |
| No `.env`, `pytest -m "not integration"` | 91 passed |
| No `.env`, server tests | The missing variables are listed |

In the project, on the real port 9876: 94 passed, and the server stopped afterwards.

## "Done when" list

| Item | Checked by |
|---|---|
| A fixture starts the server, waits, and stops it even if a test fails | test that fails on purpose, on the copy |
| A busy port gives a clear message and the other program keeps running | run on the copy |
| The six expected tools are discovered | server test |
| "Daniel" returns E002 and E017 | server test |
| Webex returns 40, 42 and over the limit | server test |
| The unit tests run alone, with no `.env` and no server | run on the copy |
