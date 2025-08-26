from app import executor


if __name__ == "__main__":
    code = """
import dash
from dash import dcc, html
import plotly.graph_objects as go

fig = go.Figure()
fig.add_trace(go.Scatter(x=[1, 2, 3, 4, 5], y=[10, 11, 12, 13, 14]))
fig.update_layout(title="Interactive Chart", height=400)

fig.show(renderer="browser")
"""

    res = executor.execute_code(code, timeout=100.0)
    print(res)

