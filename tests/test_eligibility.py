import pytest

import supervisor
from fakes import fake_tools, scripted
from supervisor import RoleCheck, compare_titles

REQUEST = {"request": "I'm E010 and Webex says I'm not licensed"}
POLICY = "Customer Success Managers need Webex."


@pytest.mark.parametrize("title, policy_titles, confirmed", [
    ("Customer Success Manager", ["Customer Success Managers"], True),
    ("customer success manager", ["Customer Success Managers"], True),
    ("Customer Success Specialist", ["Customer Success Managers"], False),
    ("Customer Success Specialist", ["Customer Success Specialist"], False),  # not in the policy report
    ("Customer Success Specialist", [], False),
    ("", ["Customer Success Managers"], False),
    ("", [""], False),
])
def test_only_the_exact_title_is_confirmed(title, policy_titles, confirmed):
    check = RoleCheck(employee_titles=[title], policy_titles=policy_titles, seats=[])
    assert compare_titles(check, f"The employee is a {title}.", POLICY)["confirmed"] is confirmed


def test_an_employee_title_missing_from_the_records_is_not_confirmed():
    check = RoleCheck(employee_titles=["Customer Success Manager"], policy_titles=["Customer Success Managers"], seats=[])
    assert not compare_titles(check, "Rachel Stein, Customer Success Specialist", POLICY)["confirmed"]


def test_two_people_with_the_same_name_are_not_confirmed():
    check = RoleCheck(
        employee_titles=["Customer Success Manager", "HR Coordinator"], policy_titles=["Customer Success Managers"], seats=[]
    )
    records = "Maya Cohen, Customer Success Manager. Maya Rosen, HR Coordinator."
    assert not compare_titles(check, records, POLICY)["confirmed"]


def model_with(records, titles=([], []), team=("records", "policy")):
    specs = supervisor.WORKER_SPECS
    routes = {specs["records"].prompt: [records], specs["policy"].prompt: [POLICY]}
    return scripted("answer", team=team, titles=titles, routes=routes)


async def test_decide_gets_the_result_of_the_check():
    model = model_with("Rachel, Customer Success Specialist", (["Customer Success Specialist"], ["Customer Success Managers"]))
    result = await supervisor.build_graph(model, fake_tools()).ainvoke(REQUEST)
    assert result["eligibility"]["confirmed"] is False
    assert "[eligibility] not confirmed" in model.prompts[-1][-1].text


async def test_decide_is_told_to_ask_when_two_people_match():
    titles = (["Customer Success Manager", "HR Coordinator"], ["Customer Success Managers"])
    model = model_with("Maya Cohen, Customer Success Manager. Maya Rosen, HR Coordinator.", titles)
    await supervisor.build_graph(model, fake_tools()).ainvoke(REQUEST)
    assert "ask which one is meant" in model.prompts[-1][-1].text


async def test_a_failed_report_means_not_confirmed():
    model = model_with(RuntimeError("throttled"), (["Customer Success Manager"], ["Customer Success Managers"]))
    result = await supervisor.build_graph(model, fake_tools()).ainvoke(REQUEST)
    assert result["eligibility"]["confirmed"] is False
    assert result["messages"][-1].text == "answer"


async def test_a_failed_check_means_not_confirmed():
    model = model_with("Maya, Customer Success Manager")
    model.structured[1] = {}  # doesn't fit RoleCheck, so the call raises
    result = await supervisor.build_graph(model, fake_tools()).ainvoke(REQUEST)
    assert result["eligibility"]["confirmed"] is False


async def test_no_check_without_both_reports():
    result = await supervisor.build_graph(model_with("", team=["policy"]), fake_tools()).ainvoke(REQUEST)
    assert "eligibility" not in result
