"""Which requests the Direct mode relay answers with a stream."""

import json

import pytest

from codexapter.retry_relay import _asks_for_stream


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ({"stream": True}, True),
        ({"stream": False}, False),
        ({}, False),
        ({"stream": False, "messages": [{"content": [{"type": "tool_use", "input": {"stream": True}}]}]}, False),
        ({"stream": True, "input": [{"arguments": '{"stream": false}'}]}, True),
        ([{"stream": True}], False),
    ],
)
def test_only_the_request_itself_counts(body, expected):
    assert _asks_for_stream(json.dumps(body).encode()) is expected


def test_an_unreadable_request_is_judged_by_its_text():
    assert _asks_for_stream(b'{"stream": true, ')
    assert not _asks_for_stream(b"not json")
