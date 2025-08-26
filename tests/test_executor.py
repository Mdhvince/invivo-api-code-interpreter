import re

from app.executor import execute_code


def test_success_simple_expression():
    res = execute_code("1 + 1")
    assert res.ok is True
    assert res.result == 2
    assert res.stderr == ""
    assert res.timed_out is False


def test_print_captured():
    code = "print('hello')\n3 * 7"
    res = execute_code(code)
    assert res.ok is True
    assert "hello" in res.stdout
    assert res.result == 21


def test_error_traceback_returned():
    res = execute_code("1/0")
    assert res.ok is False
    assert res.error and "ZeroDivisionError" in res.error
    assert res.traceback and "ZeroDivisionError" in res.traceback


def test_timeout_infinite_loop():
    res = execute_code("while True: pass", timeout=0.5)
    assert res.ok is False
    assert res.timed_out is True
    assert res.error == "Timed out"


def test_allowed_import_math():
    res = execute_code("import math\nmath.sqrt(9)")
    assert res.ok is True
    assert res.result == 3.0


def test_disallowed_import_os():
    res = execute_code("import os\n1+1")
    assert res.ok is False
    assert res.error and "ImportError" in res.error


def test_plotly_figure_serialized():
    code = (
        "import plotly.graph_objects as go\n"
        "fig = go.Figure(data=[go.Bar(y=[1,2,3])])\n"
        "fig"
    )
    res = execute_code(code)
    assert res.ok is True
    assert res.result_type == "plotly_figure"
    assert isinstance(res.result, dict)
    assert "data" in res.result and "layout" in res.result


def test_matplotlib_figure_serialized_png():
    code = (
        "import matplotlib.pyplot as plt\n"
        "fig, ax = plt.subplots()\n"
        "ax.plot([1,2,3], [1,4,9])\n"
        "fig"
    )
    res = execute_code(code)
    assert res.ok is True
    assert res.result_type == "matplotlib_figure"
    assert isinstance(res.result, dict)
    assert res.result.get("format") == "png"
    img_b64 = res.result.get("image_base64", "")
    assert isinstance(img_b64, str) and len(img_b64) > 0


def test_seaborn_axes_serialized_png():
    code = (
        "import seaborn as sns\n"
        "import matplotlib.pyplot as plt\n"
        "ax = sns.lineplot(x=[1,2,3], y=[1,4,9])\n"
        "ax"
    )
    res = execute_code(code)
    assert res.ok is True
    assert res.result_type == "matplotlib_figure"
    assert isinstance(res.result, dict)
    assert res.result.get("format") == "png"
    assert isinstance(res.result.get("image_base64", ""), str) and len(res.result["image_base64"]) > 0
