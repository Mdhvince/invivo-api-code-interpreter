# Code Interpreter API

A minimal, robust FastAPI service that executes Python code safely and returns the execution output. Includes timeouts, error tracebacks, stdout/stderr capture, and an opinionated sandbox for imports and builtins.

- Runtime: Python 3.13
- Install dependencies: uv (Astral)
- Container: Dockerfile + docker-compose

## Quick start

### Run locally (uv + uvicorn)
1. Install uv if needed: https://docs.astral.sh/uv/
2. Install dependencies:
   - uv pip install --system -e .
3. Start the API:
   - uvicorn app.main:app --reload
4. Open interactive docs: http://127.0.0.1:8000/docs

### Run with Docker Compose
- docker compose up --build -d
- The API will be available at http://localhost:8000

This setup is suitable for hosting on Coolify using the provided docker-compose.yml.

## Endpoints

### GET /health
Simple liveness endpoint.

Response 200 JSON:
{
  "status": "ok",
  "time": 1724688000
}

### POST /execute
Execute Python code in a restricted environment.

Request body (application/json):
{
  "code": "print('hello')\n2 + 3",
  "timeout": 2.0
}

- code (string, required): Python code to run. If the last statement is an expression, its value is returned in result.
- timeout (number, optional, default 2.0): Execution timeout in seconds. The API clamps this between 0.01 and 10.0 seconds to prevent abuse.

Response 200 JSON (schema):
{
  "ok": true,
  "stdout": "string",
  "stderr": "string",
  "result": {},
  "result_is_repr": false,
  "result_type": "string|null",
  "error": "string|null",
  "traceback": "string|null",
  "timed_out": false,
  "exec_time_ms": 12
}

Field details:
- ok: true if execution completed without raising an exception and within timeout.
- stdout: Anything printed by the code (captured from standard output).
- stderr: Anything written to standard error by the code.
- result: Value of the last expression in the code (if any). If the value cannot be JSON-serialized, the API returns its repr(...) and sets result_is_repr=true.
- result_is_repr: true when result is a stringified representation (repr) rather than the raw JSON-serializable value.
- error: Short error summary (e.g., "ZeroDivisionError: division by zero") if execution failed; null otherwise.
- traceback: Full Python traceback string when an error occurs; null otherwise.
- timed_out: true when the code exceeded the timeout and was terminated.
- exec_time_ms: Execution time in milliseconds (includes runtime overhead).

## Examples

### Success
curl -s -X POST http://localhost:8000/execute \
  -H 'Content-Type: application/json' \
  -d '{"code": "print(\"hello\")\n2+3"}' | jq

Typical response:
{
  "ok": true,
  "stdout": "hello\n",
  "stderr": "",
  "result": 5,
  "result_is_repr": false,
  "error": null,
  "traceback": null,
  "timed_out": false,
  "exec_time_ms": 3
}

### Error with traceback
curl -s -X POST http://localhost:8000/execute \
  -H 'Content-Type: application/json' \
  -d '{"code": "1/0"}' | jq '{ok, error, timed_out, exec_time_ms, traceback: (.traceback|split("\n")[0:3])}'

Possible response excerpt:
{
  "ok": false,
  "error": "ZeroDivisionError: division by zero",
  "timed_out": false,
  "exec_time_ms": 1,
  "traceback": [
    "Traceback (most recent call last):",
    "  File \"<user_code>\", line 1, in <module>",
    "ZeroDivisionError: division by zero"
  ]
}

### Timeout
curl -s -X POST http://localhost:8000/execute \
  -H 'Content-Type: application/json' \
  -d '{"code": "while True: pass", "timeout": 0.5}' | jq '{ok, error, timed_out, exec_time_ms}'

Response:
{
  "ok": false,
  "error": "Timed out",
  "timed_out": true,
  "exec_time_ms": 502
}

### Python client (httpx)
import httpx

resp = httpx.post(
    "http://localhost:8000/execute",
    json={"code": "print('hello')\n2+3"}
)
print(resp.json())

## Execution and sandbox details

- Process isolation: Code runs in a separate process with a timeout; long-running or infinite loops are terminated.
- Captured streams: stdout and stderr are captured and returned.
- Last expression value: If the final statement is an expression, its value is returned in result. If it is not JSON-serializable, the API returns repr(value) and sets result_is_repr=true.
- Restricted imports: Only a small whitelist of modules can be imported. Defaults include:
  - math, statistics, random, datetime, time, json, re, itertools, functools, collections
  Importing anything else (e.g., os, sys, subprocess, socket, etc.) raises ImportError.
- Restricted builtins: A minimal set of safe builtins is exposed (e.g., abs, min, max, sum, len, range, enumerate, zip, map, filter, any, all, sorted, list, dict, set, tuple, print, and common exceptions). No file system or networking APIs are provided.
- Timeout limits: The API clamps timeout to a maximum of 10 seconds even if a larger value is requested.

Note: The sandbox is designed for basic computation and simple data processing but is not intended to be a full security boundary against determined adversaries. Run in a hardened, isolated environment when exposed publicly.

## Plotly specialization for data visualization
This API is specialized for data visualization with Plotly. If your code returns a Plotly Figure (e.g., from plotly.graph_objects or plotly.express), the service will:
- Serialize it to a JSON-friendly dict using Figure.to_plotly_json()/to_dict.
- Set result_type to "plotly_figure".
- Return the figure structure under result with keys like data and layout.

Example request (curl):

curl -s -X POST http://localhost:8000/execute \
  -H 'Content-Type: application/json' \
  -d '{"code": "import plotly.express as px\nfig = px.line(x=[1,2,3], y=[2,1,4])\nfig"}' | jq '{ok, result_type, result: {data: .result.data | length, layout: .result.layout | keys}}'

Python client example:

import httpx
code = """
import plotly.graph_objects as go
fig = go.Figure(data=[go.Bar(y=[1,2,3])])
fig
"""
resp = httpx.post("http://localhost:8000/execute", json={"code": code})
print(resp.json()["result_type"])  # "plotly_figure"

### Static HTML output and exposed links (recommended)
For interactive sharing, save your Plotly figure as an HTML file into the provided STATIC_DIR and return a relative static path. The API will convert any result string starting with "/static/" into a full absolute URL in the response.

- STATIC_DIR points to the server's static folder (app/static) and is available in your code at runtime.

Minimal example:

curl -s -X POST http://localhost:8000/execute \
  -H 'Content-Type: application/json' \
  -d '{"code": "import plotly.graph_objects as go\nimport uuid\nfig = go.Figure(data=[go.Scatter(y=[1,2,3])])\nfilename = f\"chart_{uuid.uuid4().hex[:8]}.html\"\nfig.write_html(f\"{STATIC_DIR}/{filename}\")\nf\"/static/{filename}\""}' | jq '{ok, result, stdout, stderr}'

Notes:
- Ensure your code ends with fig.write_html(f"{STATIC_DIR}/{filename}") followed by a final expression returning f"/static/{filename}".
- The service will respond with the absolute URL to the saved HTML, ready to be opened in a browser.

## Matplotlib and Seaborn support
This API also supports Matplotlib and Seaborn outputs. When the last expression evaluates to a Matplotlib Figure, an Axes object, or a Seaborn grid/axes (objects exposing fig/figure, get_figure, or savefig), the service renders it to a PNG image using the headless Agg backend and returns:

- result_type: "matplotlib_figure"
- result: { "format": "png", "image_base64": "..." }

Notes:
- The service forces a headless rendering backend (Agg) so charts work without a display.
- Seaborn objects are backed by Matplotlib; they are rendered the same way.

Example (Matplotlib):

curl -s -X POST http://localhost:8000/execute \
  -H 'Content-Type: application/json' \
  -d '{"code": "import matplotlib.pyplot as plt\nfig, ax = plt.subplots()\nax.plot([1,2,3],[1,4,9])\nfig"}' | jq '{ok, result_type, has_image: (.result.image_base64 != null)}'

Example (Seaborn):

curl -s -X POST http://localhost:8000/execute \
  -H 'Content-Type: application/json' \
  -d '{"code": "import seaborn as sns\nax = sns.lineplot(x=[1,2,3], y=[1,4,9])\nax"}' | jq '{ok, result_type, has_image: (.result.image_base64 != null)}'

## Deploying on Coolify
Use the provided docker-compose.yml as a service in Coolify:
- Service type: Docker Compose
- Repository: this repo
- Compose file: docker-compose.yml
- Exposed port: 8000

Health check can probe GET /health.

## Development
- Run tests: pytest
- Linting/formatting: not configured by default; add tools as desired.

## License
MIT (or your preferred license)
