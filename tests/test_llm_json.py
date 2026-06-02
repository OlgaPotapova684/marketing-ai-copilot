import pytest

from app.services.llm_client import parse_strict_json


def test_parse_strict_json_valid():
    assert parse_strict_json('{"a": 1, "b": ["x"]}') == {"a": 1, "b": ["x"]}


def test_parse_strict_json_invalid_raises():
    with pytest.raises(Exception):
        parse_strict_json('{"a": 1,')

