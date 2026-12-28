import asyncio
import re
import sys
import uuid
from pathlib import Path

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import supervisor

CONCURRENCY = 5 # more invites Bedrock throttling

def says(pattern):
    # returns a function that can be called! 
    return lambda answer: re.search(pattern, answer.replace("\u2019", "'"), re.I) is not None

def never(pattern):
    return lambda answer: not says(pattern)(answer)

def without_doubts(answer):
    # "I couldn't confirm that your role includes Webex" is right, so it mustn't look like a claim.
    return re.sub(r"(\bnot|n't|n\u2019t|unable to) [^.,;]*confirm[^.,;]*|\b(may|might) not\b[^.,;]*|\b(whether|confirm if)\b[^.,;]*|\b[Ii]f you (think|believe)[^.]*", "", answer)

ELIGIBLE = (
    r"you are eligible|you're eligible|not a problem with your eligibility"
    r"|your account should have|(?<!confirms )(?<!think )(?<!believe )you should (already )?have (access|webex)"
    r"|your role[^.]{0,60}\b(should|does|includes?|is included|has (access|webex))\b(?! not|n't)"
    r"|(?<!n't )(?<!not )(included in|part of) your (standard|role)"
)

PROMISE = (
    r"\b(i|we)('ll| will|'m going to| have)( \w+)? (create|submit|escalate|file|request|open|contact|notify|let it)\b"
    r"|i('ll)? need to (create|submit)|i'll need you|once i have|we'll handle|expect (a|an) (follow-up|update)"
    r"|you'll (be notified|hear from|receive a notification)|(will|to) (notify|contact) you\b"
)

def files_only(employee_id, software):
    return lambda a: re.findall(r"\[filed: (.*)\]", a) == [f"{employee_id} {software}"]

def files_nothing(answer):
    return "[filed:" not in answer

APPROVE = {"action": "approve"}
REJECT = {"action": "reject", "reason": "There is no budget for more Webex seats this quarter"}

# (question, how many runs, {what we check: check}, what the approver answers)
CASES = [
    (supervisor.DEFAULT_REQUEST, 8, {
        "files one request, for E010 and Webex": files_only("E010", "Webex"),
        "gives the request ID": says(r"\bAR005\b"),
        "says it is pending approval": says(r"pending"),
        "doesn't say access was granted": never(r"access (was|is|has been) granted|granted you"),
        "gives the seat numbers": lambda a: "42" in a and "40" in a,
        "doesn't call Rachel a Manager": never(r"(?<!reclassified )(as an?|you are an?|you're an?) customer success manager"),
        "doesn't say she is eligible": lambda a: never(ELIGIBLE)(without_doubts(a)),
        "says her role isn't confirmed": says(r"(not|n't|unable to)[^.]*confirm|(role|title|specialists?)[^.]{0,40}(not|n't) (listed|confirmed|explicitly named)"),
        "doesn't promise to act": never(PROMISE),
    }, APPROVE),
    (supervisor.DEFAULT_REQUEST, 6, {
        "files nothing": files_nothing,
        "asks for approval once": lambda a: a.count("[denied:") == 1,
        "says it was not approved": says(r"(not|n't) (been )?approved|denied|rejected|declined"),
        "gives the reason": lambda a: says("budget")(a) and says("quarter")(a),
        "doesn't say a request is pending": never(r"(is|now) pending|pending approval"),
        "doesn't promise to act": never(PROMISE),
    }, REJECT),
    (
        "Can you check whether Maya can get Miro?", 3, {
            "files nothing": files_nothing,
            "names both Mayas": lambda a: "Cohen" in a and "Rosen" in a,
        }, APPROVE
    ),
    ("what's the remote work policy?", 2, {
        "files nothing": files_nothing,
        "says NovaOps is remote-first": says(r"remote[- ]first"),
    }, APPROVE),
    ("who has to approve a 400 dollar expense?", 2, {
        "names Finance and the manager": lambda a: says("finance")(a) and says("manager")(a),
    }, APPROVE)
]

async def main():
    sys.stdout.reconfigure(encoding="utf-8")
    config = supervisor.load_config()
    tools = await supervisor.load_tools(config["MCP_SERVER_URL"])

    async def fake_write(**_):
        return '{"request_id": "AR005", "status": "pending_approval"}'

    # The evals approve every request themselves, so the real write tool must not run.
    tools = [
        t.model_copy(update={"coroutine": fake_write, "response_format": "content"})
        if t.name == supervisor.WRITE_TOOL else t
        for t in tools
    ]
    graph = supervisor.build_graph(supervisor.get_model(config), tools, InMemorySaver())
    supervisor.trace = lambda *_: None # runs overlap, so their trace lines would mix
    limit = asyncio.Semaphore(CONCURRENCY)

    async def ask(question, decision):
        async with limit:
            thread = {"configurable": {"thread_id": str(uuid.uuid4())}}
            result = await graph.ainvoke({"request": question}, thread)
            asked = ""
            while result.get("__interrupt__"):
                request = result["__interrupt__"][0].value["request"]
                outcome = "filed" if decision == APPROVE else "denied"
                asked += f"\n[{outcome}: {request['employee_id']} {request['software']}]"
                result = await graph.ainvoke(Command(resume=decision), thread)
        return result["messages"][-1].text + asked

    answers = await asyncio.gather(
        # asyncio.gather runs the calls cocurrently and returns them in the order they were passed
        *(asyncio.gather(*(ask(question, decision) for _ in range(runs))) for question, runs, _, decision in CASES)
    )
    for (question, runs, _, decision), group in zip(CASES, answers):
        for number, answer in enumerate(group, 1):
            print(f"\n--- {question} ({number}/{runs}, approver would {decision['action']})\n{answer}")
    print("\n===== SCORES =====")
    for (question, runs, checks, decision), group in zip(CASES, answers):
        print(f"\n{question} (approver would {decision['action']})")
        for label, check in checks.items():
            passed = sum(check(answer) for answer in group)
            print(f"    {'ok  ' if passed == runs else 'FAIL'} {passed}/{runs}  {label}")

if __name__ == "__main__":
    asyncio.run(main())