from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _post(code: str, timeout: float | None = None):
    payload = {"code": code}
    if timeout is not None:
        payload["timeout"] = timeout
    return client.post("/execute", json=payload)


def assert_ok_result(resp, expected_result, stdout_contains: str | None = None):
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True
    assert data["timed_out"] is False
    assert data["stderr"] == ""
    if stdout_contains is not None:
        assert stdout_contains in data["stdout"], data
    assert data["result"] == expected_result, data


def test_double_quoted_python_literal_code_unwrapped_and_executed():
    # The API receives a fully quoted Python string literal containing escaped newlines
    code_literal = '"print(\'x\')\\n2+3"'
    r = _post(code_literal)
    assert_ok_result(r, 5, stdout_contains="x")


def test_single_quoted_python_literal_code_unwrapped_and_executed():
    code_literal = "'print(\\'y\\')\\n10+32'"
    r = _post(code_literal)
    assert_ok_result(r, 42, stdout_contains="y")


def test_escaped_newlines_without_wrapping_literal_are_unescaped():
    code_escaped = "print('z')\\n3+4"
    r = _post(code_escaped)
    assert_ok_result(r, 7, stdout_contains="z")


def test_crlf_newlines_normalized():
    code_crlf = "print('w')\r\n6+1"
    r = _post(code_crlf)
    assert_ok_result(r, 7, stdout_contains="w")


def test_whitespace_padded_literal_unwrapped():
    code_literal = "   '1+1'   "
    r = _post(code_literal)
    assert_ok_result(r, 2)
