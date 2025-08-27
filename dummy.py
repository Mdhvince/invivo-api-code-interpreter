from app import executor


if __name__ == "__main__":
    code = """
import plotly.graph_objects as go
import uuid

fig = go.Figure()
fig.add_trace(go.Scatter(x=[1, 2, 3, 4, 5], y=[10, 11, 12, 13, 14]))
fig.update_layout(title="Interactive Chart", height=400)

# Save to static directory using provided STATIC_DIR and return relative URL
filename = f"chart_{uuid.uuid4().hex[:8]}.html"
fig.write_html(f"{STATIC_DIR}/{filename}")
f"/static/{filename}"
"""

    res = executor.execute_code(code, timeout=100.0)
    print(res)
