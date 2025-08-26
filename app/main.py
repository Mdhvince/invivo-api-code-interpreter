from __future__ import annotations

import time
from typing import Optional

from fastapi import FastAPI
from pydantic import BaseModel, Field

from .executor import execute_code

app = FastAPI(title="Code Interpreter API", version="0.1.0")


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


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "time": int(time.time())}


@app.post("/execute", response_model=ExecuteResponse)
async def execute(req: ExecuteRequest) -> ExecuteResponse:
    # Cap timeout to prevent abuse
    timeout = min(max(req.timeout or 2.0, 0.01), 10.0)
    result = execute_code(req.code, timeout=timeout)
    return ExecuteResponse(**result.as_dict())
