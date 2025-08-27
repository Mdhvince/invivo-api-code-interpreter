from __future__ import annotations

import ast
import time
from typing import Optional

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .executor import execute_code

app = FastAPI(title="Code Interpreter API", version="0.1.0")
app.mount("/static", StaticFiles(directory="app/static"), name="static")


class ExecuteRequest(BaseModel):
    code: str = Field(..., description="Python code to execute")
    timeout: Optional[float] = Field(2.0, gt=0, description="Timeout in seconds (max 10s)")


class ExecuteResponse(BaseModel):
    ok: bool
    stdout: str
    stderr: str
    result: object | None
    result_is_repr: bool
    result_type: str | None = Field(None, description="Type tag for special results, e.g., 'plotly_figure'")
    error: str | None
    traceback: str | None
    timed_out: bool
    exec_time_ms: int
    
    @property
    def clickable_links(self) -> list[str]:
        """Extract clickable links from result if it's a static file path"""
        if isinstance(self.result, str) and self.result.startswith("/static/"):
            return [self.result]
        return []


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "time": int(time.time())}


@app.post("/execute", response_model=ExecuteResponse)
async def execute(req: ExecuteRequest, request: Request) -> ExecuteResponse:
    # Cap timeout to prevent abuse
    timeout = min(max(req.timeout or 2.0, 0.01), 10.0)

    # Normalize incoming code payload to handle quoted/escaped forms
    normalized_code = _normalize_code_payload(req.code)

    result = execute_code(normalized_code, timeout=timeout)
    
    # Convert relative static paths to full URLs
    response_data = result.as_dict()
    if isinstance(response_data.get("result"), str) and response_data["result"].startswith("/static/"):
        base_url = str(request.base_url).rstrip("/")
        response_data["result"] = f"{base_url}{response_data['result']}"
    
    return ExecuteResponse(**response_data)



def _normalize_code_payload(raw: str) -> str:
    """
    Normalize incoming code to handle cases where the client sends:
    - a fully quoted Python string literal (e.g., "\"print('x')\\n2+3\"")
    - a JSON-escaped string with backslash-escaped newlines/tabs

    Steps:
    1) If the whole payload looks like a single quoted Python string, unwrap via ast.literal_eval.
    2) If there are no real newlines but there are escape sequences, unescape \n, \r, \t to real characters.
    3) Normalize newlines to \n.
    """
    if not isinstance(raw, str):
        return raw

    s = raw
    st = s.strip()

    # 1) Unwrap a whole-string Python literal
    if len(st) >= 2 and st[0] in ("'", '"') and st[-1] == st[0]:
        try:
            val = ast.literal_eval(st)
            if isinstance(val, str):
                s = val
                st = s.strip()
        except Exception:
            # Not a valid literal; keep original
            pass

    # 2) If the string has no real newlines but contains escaped ones, unescape
    if ("\\n" in s or "\\r" in s or "\\t" in s) and ("\n" not in s and "\r" not in s):
        s = s.replace("\\n", "\n").replace("\\r", "\r").replace("\\t", "\t")

    # 3) Normalize newlines
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    return s
