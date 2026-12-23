"""Unit tests for the Lambda handler. Bedrock and the database are replaced by fakes."""
import json, os

os.environ.setdefault("MODEL_ID", "test-model")
os.environ.setdefault("API_KEY", "test-key")
os.environ.setdefault("DB_HOST", "localhost")
os.environ.setdefault("DB_PASSWORD", "test-password")
os.environ.setdefault("AWS_DEFAULT_REGION", "eu-north-1")
os.environ.setdefault("AWS_ACCESS_KEY_ID", "test")
os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "test")

import pytest
import lambda_function as lf

ROWS = [
    (1, "doc-a.pdf", "first passage text", 0.10),
    (2, "doc-b.pdf", "second passage text", 0.20),
    (3, "doc-a.pdf", "third passage text", 0.30),
]


class FakeCursor:
    def __init__(self):
        self.calls = []

    def execute(self, sql, params=None):
        self.calls.append((sql, params))

    def fetchall(self):
        return ROWS


class FakeConn:
    def __init__(self, cursor):
        self._cursor = cursor

    def cursor(self):
        return self._cursor


@pytest.fixture
def backend(monkeypatch):
    cursor = FakeCursor()
    converse_calls = []

    def fake_converse(**kwargs):
        converse_calls.append(kwargs)
        return {
            "output": {"message": {"content": [{"text": "the answer"}]}},
            "usage": {"inputTokens": 120, "outputTokens": 7},
        }

    monkeypatch.setattr(lf, "API_KEY", "test-key")
    monkeypatch.setattr(lf, "DEFAULT_TOP_K", 5)
    monkeypatch.setattr(lf, "embed", lambda text: [0.1, 0.2, 0.3])
    monkeypatch.setattr(lf, "get_conn", lambda: FakeConn(cursor))
    monkeypatch.setattr(lf.bedrock, "converse", fake_converse)
    return {"cursor": cursor, "converse": converse_calls}


def make_event(body=None, key="test-key", header="x-api-key"):
    headers = {header: key} if key is not None else {}
    if body is not None and not isinstance(body, str):
        body = json.dumps(body)
    return {"headers": headers, "body": body}


def call(event):
    resp = lf.lambda_handler(event, None)
    return resp["statusCode"], json.loads(resp["body"])


def test_missing_api_key_is_rejected(backend):
    status, body = call(make_event({"question": "hi"}, key=None))
    assert status == 401 and body["error"] == "unauthorized"


def test_wrong_api_key_is_rejected(backend):
    status, _ = call(make_event({"question": "hi"}, key="wrong"))
    assert status == 401


def test_api_key_header_is_case_insensitive(backend):
    status, _ = call(make_event({"question": "hi"}, header="X-Api-Key"))
    assert status == 200


def test_invalid_json_body_is_rejected(backend):
    status, body = call(make_event("{not json"))
    assert status == 400 and "json" in body["error"]


def test_empty_question_is_rejected(backend):
    status, _ = call(make_event({"question": "   "}))
    assert status == 400


def test_missing_question_is_rejected(backend):
    status, _ = call(make_event({}))
    assert status == 400


def test_question_over_300_characters_is_rejected(backend):
    status, _ = call(make_event({"question": "x" * 301}))
    assert status == 400


def test_question_of_exactly_300_characters_is_accepted(backend):
    status, _ = call(make_event({"question": "x" * 300}))
    assert status == 200


def test_non_numeric_top_k_is_rejected(backend):
    status, body = call(make_event({"question": "hi", "top_k": "lots"}))
    assert status == 400 and "top_k" in body["error"]


@pytest.mark.parametrize("requested,expected", [(99, 10), (0, 1), (-4, 1), (3, 3)])
def test_top_k_is_clamped(backend, requested, expected):
    status, body = call(make_event({"question": "hi", "top_k": requested}))
    assert status == 200 and body["top_k"] == expected
    sql, params = backend["cursor"].calls[-1]
    assert params[1] == expected


def test_default_top_k_is_used_when_not_given(backend):
    status, body = call(make_event({"question": "hi"}))
    assert status == 200 and body["top_k"] == 5


def test_successful_response_shape(backend):
    status, body = call(make_event({"question": "what is this?"}))
    assert status == 200
    assert body["answer"] == "the answer"
    assert body["sources"] == ["doc-a.pdf", "doc-b.pdf"]
    assert [p["chunk_id"] for p in body["passages"]] == [1, 2, 3]
    assert body["passages"][0] == {
        "chunk_id": 1, "doc": "doc-a.pdf", "text": "first passage text", "distance": 0.1,
    }
    assert body["usage"] == {"input_tokens": 120, "output_tokens": 7}
    assert isinstance(body["latency_ms"], int)


def test_model_receives_context_question_and_grounding_instruction(backend):
    call(make_event({"question": "what is this?"}))
    sent = backend["converse"][0]
    prompt = sent["messages"][0]["content"][0]["text"]
    assert "first passage text" in prompt and "third passage text" in prompt
    assert "what is this?" in prompt
    assert "only using the context" in sent["system"][0]["text"]
    assert sent["inferenceConfig"]["maxTokens"] == 500


def test_internal_errors_do_not_leak_details(backend, monkeypatch):
    def boom(text):
        raise RuntimeError("secret database detail")

    monkeypatch.setattr(lf, "embed", boom)
    status, body = call(make_event({"question": "hi"}))
    assert status == 500
    assert body == {"error": "server error"}
    assert "secret" not in json.dumps(body)
    assert lf.conn is None
