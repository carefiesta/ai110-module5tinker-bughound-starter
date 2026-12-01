from bughound_agent import BugHoundAgent
from llm_client import MockClient


def test_workflow_runs_in_offline_mode_and_returns_shape():
    agent = BugHoundAgent(client=None)  # heuristic-only
    code = "def f():\n    print('hi')\n    return True\n"
    result = agent.run(code)

    assert isinstance(result, dict)
    assert "issues" in result
    assert "fixed_code" in result
    assert "risk" in result
    assert "logs" in result

    assert isinstance(result["issues"], list)
    assert isinstance(result["fixed_code"], str)
    assert isinstance(result["risk"], dict)
    assert isinstance(result["logs"], list)
    assert len(result["logs"]) > 0


def test_offline_mode_detects_print_issue():
    agent = BugHoundAgent(client=None)
    code = "def f():\n    print('hi')\n    return True\n"
    result = agent.run(code)

    assert any(issue.get("type") == "Code Quality" for issue in result["issues"])


def test_offline_mode_proposes_logging_fix_for_print():
    agent = BugHoundAgent(client=None)
    code = "def f():\n    print('hi')\n    return True\n"
    result = agent.run(code)

    fixed = result["fixed_code"]
    assert "logging" in fixed
    assert "logging.info(" in fixed


def test_mock_client_forces_llm_fallback_to_heuristics_for_analysis():
    # MockClient returns non-JSON for analyzer prompts, so agent should fall back.
    agent = BugHoundAgent(client=MockClient())
    code = "def f():\n    print('hi')\n    return True\n"
    result = agent.run(code)

    assert any(issue.get("type") == "Code Quality" for issue in result["issues"])
    # Ensure we logged the fallback path
    assert any("Falling back to heuristics" in entry.get("message", "") for entry in result["logs"])


import json


class InvalidSeverityClient:
    """Returns parseable JSON, but uses a severity the analyzer should reject."""

    def complete(self, system_prompt: str, user_prompt: str) -> str:
        if "Return ONLY valid JSON" in system_prompt:
            return json.dumps(
                [
                    {
                        "type": "Reliability",
                        "severity": "Critical",
                        "msg": "Something looks wrong.",
                    }
                ]
            )
        return "def f():\n    return True\n"


class OverEditClient:
    """Returns valid low-severity issues, then a much larger rewrite of the file."""

    def complete(self, system_prompt: str, user_prompt: str) -> str:
        if "Return ONLY valid JSON" in system_prompt:
            return json.dumps(
                [
                    {
                        "type": "Code Quality",
                        "severity": "Low",
                        "msg": "Found a print statement.",
                    }
                ]
            )
        return """import os
import sys
import json
import logging
import traceback
import datetime

def f():
    logging.info("hi")
    for i in range(10):
        logging.info(str(i))
    if True:
        logging.info("done")
    return True

def unused_helper():
    return os.getcwd()
"""


def test_invalid_severity_falls_back_to_heuristics():
    agent = BugHoundAgent(client=InvalidSeverityClient())
    code = "def f():\n    print('hi')\n    return True\n"
    result = agent.run(code)

    assert any(issue.get("type") == "Code Quality" for issue in result["issues"])
    assert any(
        "failed validation" in entry.get("message", "")
        or "Falling back to heuristics" in entry.get("message", "")
        for entry in result["logs"]
    )


def test_overediting_guardrail_blocks_autofix():
    original = "def f():\n    print('hi')\n    return True\n"
    agent = BugHoundAgent(client=OverEditClient())
    result = agent.run(original)

    risk = result["risk"]
    assert risk["should_autofix"] is False
    assert any("over-editing" in reason.lower() for reason in risk["reasons"])
    assert risk["score"] < 95
