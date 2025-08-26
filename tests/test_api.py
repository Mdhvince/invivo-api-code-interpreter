from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "ok"
    assert isinstance(data["time"], int)


essentials = {
    "ok", "stdout", "stderr", "result", "result_is_repr",
    "error", "traceback", "timed_out", "exec_time_ms"
}


def test_execute_success():
    r = client.post("/execute", json={"code": "print('x')\n2+3"})
    assert r.status_code == 200
    data = r.json()
    assert essentials.issubset(data.keys())
    assert data["ok"] is True
    assert "x" in data["stdout"]
    assert data["result"] == 5


def test_execute_error_returns_traceback():
    r = client.post("/execute", json={"code": "1/0"})
    data = r.json()
    assert data["ok"] is False
    assert "ZeroDivisionError" in data["error"]
    assert data["traceback"] and "ZeroDivisionError" in data["traceback"]


def test_execute_timeout():
    r = client.post("/execute", json={"code": "while True: pass", "timeout": 0.5})
    data = r.json()
    assert data["ok"] is False
    assert data["timed_out"] is True
    assert data["error"] == "Timed out"


def test_execute_plotly_returns_json_figure():
    code = (
        "import plotly.graph_objects as go\n"
        "go.Figure(data=[go.Scatter(y=[1,2,3])])"
    )
    r = client.post("/execute", json={"code": code})
    assert r.status_code == 200
    data = r.json()
    assert data["ok"] is True
    assert data.get("result_type") == "plotly_figure"
    assert isinstance(data["result"], dict)
    assert "data" in data["result"] and "layout" in data["result"]



def test_execute_matplotlib_returns_png_base64():
    code = (
        "import matplotlib.pyplot as plt\n"
        "fig, ax = plt.subplots()\n"
        "ax.plot([1,2,3],[1,4,9])\n"
        "fig"
    )
    r = client.post("/execute", json={"code": code})
    assert r.status_code == 200
    data = r.json()
    assert data["ok"] is True
    assert data.get("result_type") == "matplotlib_figure"
    assert isinstance(data.get("result"), dict)
    assert data["result"].get("format") == "png"
    assert isinstance(data["result"].get("image_base64", ""), str) and len(data["result"]["image_base64"]) > 0


def test_execute_seaborn_returns_png_base64():
    code = (
        "import seaborn as sns\n"
        "ax = sns.lineplot(x=[1,2,3], y=[1,4,9])\n"
        "ax"
    )
    r = client.post("/execute", json={"code": code})
    assert r.status_code == 200
    data = r.json()
    assert data["ok"] is True
    assert data.get("result_type") == "matplotlib_figure"
    assert isinstance(data.get("result"), dict)
    assert data["result"].get("format") == "png"
    assert isinstance(data["result"].get("image_base64", ""), str) and len(data["result"]["image_base64"]) > 0
