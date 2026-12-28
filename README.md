# Lesson 9 — Agentic Frameworks · Spec-Driven Build (SDD)

The build-it-yourself half of Lesson 9. You've studied the worked ladder in
[`../code/`](../code/) — the LCEL chain and `create_agent` (Ex1), the explicit
`StateGraph` agent (Ex2), the human gate (Ex3), and the parallel supervisor (Ex4).
Now **rebuild the top of the ladder from a spec**: a supervisor that runs specialist
sub-agents over Lesson 8's MCP tools, with a human approval gate in front of the
write — Exercise 4's architecture with Exercise 3's capability folded in. You drive a
coding agent with `PROMPT.md`, then score yourself with the `validate-lab` skill.

## How it works

You build in a **fresh clone of the build slate** so your agent starts from a focused
slate. Only the **MCP server** is provided — `server/` (Lesson 8's finished NovaOps
server) plus the `data/` it reads. Everything else is yours: the specialists and their
toolsets, who picks the team, how they run and how their findings merge, the approval
gate, and what makes the pause survive. No answer key, no rubric to game. You clone
**just** the standalone `lesson-09-agentic-frameworks-sdd` repo (§1) — the reference
answer lives in a *different* repo, so it isn't even downloaded. This `SDD/` folder (in
the reference repo) holds the **task** (`PROMPT.md`) and the **validator**
(`validate-lab/`).

## 1. Get a clean build workspace

Clone **just the build slate** into a fresh folder — also sent via WhatsApp / Google
Drive:

```bash
git <git-repo>
cd lesson-09-agentic-frameworks-sdd
# create a working .env here before the next line
source setup.sh                  # venv + deps + Bedrock smoke test
mv CLAUDE.md-example CLAUDE.md   # activate the build conventions your agent reads
```

> The slate ships only the MCP server (`server/`) + `data/` + conventions — **not**
> the supervisor, the specialists, the gate, the answer, or the rubric, and no
> `.env.example`. **Bring your own `.env`** (the same one you used for the rest of this
> lesson). It needs `AWS_ACCESS_KEY_ID` + `AWS_SECRET_ACCESS_KEY`, `AWS_REGION` (e.g.
> `us-east-1`), `BEDROCK_MODEL_ID` (`us.amazon.nova-2-lite-v1:0`), and
> `BEDROCK_EMBEDDING_MODEL_ID` (`amazon.titan-embed-text-v2:0`).
>
> **The `mcp<2` pin matters here.** `setup.sh` installs it deliberately:
> `langchain-mcp-adapters` doesn't support the MCP 2.0 SDK yet, so an unpinned install
> breaks every import with `cannot import name 'RequestContext'`. If that error appears
> mid-build, re-run `pip install "mcp<2"`. (This is homework task 1's version wall,
> pre-solved so it doesn't eat your build time.)
>
> **On Windows?** Run these from Git Bash (easiest via VS Code's integrated terminal).

## 2. Build, then run

Hand your agent the task — **`PROMPT.md` in this `SDD/` folder** (open it and paste it,
or point your agent at it). It's a *partial* spec; the load-bearing decisions are yours
(the `▢ YOU DECIDE` block — who the specialists are, who picks the team per request,
how they run and merge, and what makes the pause durable are the big ones).

Your build produces `supervisor.py` at the root of the slate. Run it in two terminals
(it talks to the server over MCP, so leave the server running):

```bash
# Terminal 1 — the shared MCP server (builds the KB index on boot, ~a second)
cd server && python server.py

# Terminal 2 — your build
python supervisor.py                                            # the Webex case
python supervisor.py "what's the remote work policy?"           # a different request
```

Approve the request the first time, then run it again and **reject** it — a build that
only handles the yes path isn't finished.

## 3. Validate

Back here in this lesson's `SDD/` folder, invoke the **validate-lab** skill. It asks for
the path to your build folder, then scores your build against the reference (the
dynamic team selection, the parallel fan-out and merge, the sub-agent design, and the
durable approval gate) out of 100 — naming what's missing, weaker, or better per check,
with a cheat prompt if you're out of time.

## Team or single agent?

`python supervisor.py --compare "<request>"` runs the team and one agent with the same five
read tools. Nothing is filed: the team stops at the approval question, and the single agent
has no write tool, so it doesn't do the filing step.

| Median of 5 runs | Webex: team | Webex: one agent | Remote work: team | Remote work: one agent |
|---|---|---|---|---|
| Time | 7.3s | 6.6s | 4.3s | 2.9s |
| Tokens | 15,464 | 11,033 | 7,084 | 5,095 |
| Model calls | 10 | 5 | 5 | 3 |
| Correct about the role | 5 of 5 | 0 of 5 | – | – |

**One agent is cheaper and faster here.** The team needs extra calls to plan, check the job
title and decide, and running the specialists in parallel doesn't make up for that.

**The team was right about the role.** The single agent said or implied in all 5 Webex runs
that the employee's role includes Webex, although its prompt told it to say that this isn't
confirmed. In the team, code compares the job titles. That check, not the number of agents,
probably makes the difference, and a single agent could use it too (not tested).

So for requests this small, a team isn't worth it for speed or cost. It pays off when the
parts are independent and slow, or when each needs its own focused prompt and tools.

Measured with 5 runs per side, one at a time. The answer after the approval is
written by code, so it costs no model call.
