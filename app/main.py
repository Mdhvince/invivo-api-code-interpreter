from __future__ import annotations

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
    result = execute_code(req.code, timeout=timeout)
    
    # Convert relative static paths to full URLs
    response_data = result.as_dict()
    if isinstance(response_data.get("result"), str) and response_data["result"].startswith("/static/"):
        base_url = str(request.base_url).rstrip("/")
        response_data["result"] = f"{base_url}{response_data['result']}"
    
    return ExecuteResponse(**response_data)
