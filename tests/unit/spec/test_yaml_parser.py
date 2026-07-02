"""Unit tests for `spec.yaml_parser.parse_pipeline_yaml`."""

from __future__ import annotations

import pytest

from pipeflow_mcp.errors import YAMLSpecError
from pipeflow_mcp.spec import parse_pipeline_yaml


def test_valid_minimal() -> None:
    out = parse_pipeline_yaml("name: foo\nstages:\n  - name: a\n  - name: b\n")
    assert out == {
        "name": "foo",
        "stages": [{"name": "a"}, {"name": "b"}],
        "metadata": None,
    }


def test_valid_with_metadata() -> None:
    out = parse_pipeline_yaml("name: p\nstages:\n  - name: a\nmetadata:\n  iteration: 3\n")
    assert out["metadata"] == {"iteration": 3}


def test_invalid_yaml_syntax() -> None:
    with pytest.raises(YAMLSpecError) as exc:
        parse_pipeline_yaml("name: foo\n  bad-indent: :\n  - x")
    assert "invalid YAML" in str(exc.value)


def test_top_level_not_mapping() -> None:
    with pytest.raises(YAMLSpecError) as exc:
        parse_pipeline_yaml("- a\n- b\n")
    assert "top-level" in str(exc.value)


def test_missing_name() -> None:
    with pytest.raises(YAMLSpecError) as exc:
        parse_pipeline_yaml("stages:\n  - name: a\n")
    assert "name" in str(exc.value)


def test_empty_name() -> None:
    with pytest.raises(YAMLSpecError) as exc:
        parse_pipeline_yaml("name: ''\nstages:\n  - name: a\n")
    assert "name" in str(exc.value)


def test_missing_stages() -> None:
    with pytest.raises(YAMLSpecError) as exc:
        parse_pipeline_yaml("name: foo\n")
    assert "stages" in str(exc.value)


def test_empty_stages() -> None:
    with pytest.raises(YAMLSpecError) as exc:
        parse_pipeline_yaml("name: foo\nstages: []\n")
    assert "stages" in str(exc.value)


def test_stage_missing_name() -> None:
    with pytest.raises(YAMLSpecError) as exc:
        parse_pipeline_yaml("name: foo\nstages:\n  - prompt: hi\n")
    assert "stages[0]" in str(exc.value)


def test_stage_wrong_type() -> None:
    with pytest.raises(YAMLSpecError) as exc:
        parse_pipeline_yaml("name: foo\nstages:\n  - 'a string'\n")
    assert "stages[0]" in str(exc.value)


def test_metadata_wrong_type() -> None:
    with pytest.raises(YAMLSpecError) as exc:
        parse_pipeline_yaml("name: foo\nstages:\n  - name: a\nmetadata: not-a-dict\n")
    assert "metadata" in str(exc.value)


def test_non_string_input() -> None:
    with pytest.raises(YAMLSpecError):
        parse_pipeline_yaml(123)  # type: ignore[arg-type]
