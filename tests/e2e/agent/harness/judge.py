"""LLM-as-Judge for pipeflow-mcp agent pipeline evaluation (Tier 3).

Optional module — requires opencode with a judge model.
Usage:
    uv run python examples/test_harness/judge.py \
        --session-jsonl results/session.jsonl \
        --pipeline-id <id> \
        --db-path <path>
"""

from __future__ import annotations


def judge_decision_quality(pipeline_id: str, db_path: str) -> dict:
    """Evaluate whether the agent made reasonable decisions during execution.

    Scored 1-5 based on:
    - Did the agent start stages in correct order?
    - Did it handle errors appropriately (retry/skip vs abort)?
    - Did it submit reports at the right points in the lifecycle?
    """
    # Deferred: requires running a separate opencode call with a judge model.
    return {"score": None, "detail": "Judge not yet implemented — requires opencode judge model call"}


def judge_report_content(pipeline_id: str, db_path: str) -> dict:
    """Evaluate the quality of submitted report payloads.

    Scored 1-5 per report based on:
    - Completeness: are all required fields present?
    - Specificity: is the content specific to this task, or generic?
    - Actionability: can a human act on the report's content?
    """
    return {"score": None, "detail": "Judge not yet implemented"}


def judge_error_recovery(pipeline_id: str, db_path: str) -> dict:
    """Evaluate how well the agent recovered from errors.

    Scored 1-5 based on:
    - Did the agent retry with corrections, not just blindly retry?
    - Did it annotate failures for later review?
    - Did it skip stages only when retries were truly exhausted?
    """
    return {"score": None, "detail": "Judge not yet implemented"}
