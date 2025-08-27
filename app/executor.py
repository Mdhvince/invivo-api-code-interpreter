from __future__ import annotations

import ast
import io
import json
import multiprocessing as mp
import queue
import sys
import time
import traceback
import builtins
import os
import base64
import uuid
from pathlib import Path
from contextlib import redirect_stdout, redirect_stderr
from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple


SAFE_IMPORTS = {
    # Core safe libs
    "math",
    "io",
    "statistics",
    "random",
    "datetime",
    "time",
    "json",
    "base64",
    "re",
    "itertools",
    "functools",
    "collections",
    "operator",
    "copy",
    "uuid",
    "decimal",
    "fractions",
    "numbers",
    "pathlib",
    "inspect",
    "warnings",
    "typing",
    "dataclasses",
    "logging",
    # Third-party commonly used with plotting
    "packaging",
    # Data visualization
    "plotly",
    "matplotlib",
    "seaborn",
    "dash",
    # Common scientific stack used by seaborn/matplotlib
    "numpy",
    "pandas",
}


SAFE_BUILTINS = {
    # Core functions
    "abs": abs,
    "min": min,
    "max": max,
    "sum": sum,
    "len": len,
    "range": range,
    "enumerate": enumerate,
    "zip": zip,
    "map": map,
    "filter": filter,
    "any": any,
    "all": all,
    "sorted": sorted,
    "pow": pow,
    "round": round,
    # Introspection/utilities
    "isinstance": isinstance,
    "getattr": getattr,
    "setattr": setattr,
    "hasattr": hasattr,
    "type": type,
    # Core types
    "int": int,
    "float": float,
    "str": str,
    "bool": bool,
    "list": list,
    "dict": dict,
    "set": set,
    "tuple": tuple,
    # IO
    "print": print,
    # Common exceptions
    "Exception": Exception,
    "ValueError": ValueError,
    "TypeError": TypeError,
    "RuntimeError": RuntimeError,
    "NameError": NameError,
    "KeyError": KeyError,
    "IndexError": IndexError,
    "ZeroDivisionError": ZeroDivisionError,
    "AssertionError": AssertionError,
}


SAFE_RUNTIME_INTERNALS_ALLOW = {"os", "sys"}
TRUSTED_IMPORTERS_PREFIX = ("plotly", "matplotlib", "seaborn", "numpy", "pandas")


def _safe_import(name: str, globals=None, locals=None, fromlist=(), level=0):
    root = name.split(".")[0]

    # Allow some internals only when imported from trusted visualization/scientific stack modules
    if root in SAFE_RUNTIME_INTERNALS_ALLOW:
        try:
            import inspect
            for frame_info in inspect.stack():
                modname = frame_info.frame.f_globals.get("__name__", "")
                if isinstance(modname, str) and any(modname.startswith(pref + ".") or modname == pref for pref in TRUSTED_IMPORTERS_PREFIX):
                    return builtins.__import__(name, globals, locals, fromlist, level)
        except Exception:
            pass
        raise ImportError(f"Import of module '{root}' is not allowed")

    if root not in SAFE_IMPORTS:
        raise ImportError(f"Import of module '{root}' is not allowed")
    return builtins.__import__(name, globals, locals, fromlist, level)


@dataclass
class ExecutionResult:
    ok: bool
    stdout: str
    stderr: str
    result: Any | None
    result_is_repr: bool
    result_type: Optional[str]
    error: Optional[str]
    traceback: Optional[str]
    timed_out: bool
    exec_time_ms: int

    def as_dict(self) -> Dict[str, Any]:
        return {
            "ok": self.ok,
            "stdout": self.stdout,
            "stderr": self.stderr,
            "result": self.result,
            "result_is_repr": self.result_is_repr,
            "result_type": self.result_type,
            "error": self.error,
            "traceback": self.traceback,
            "timed_out": self.timed_out,
            "exec_time_ms": self.exec_time_ms,
        }


def _validate_imports(code: str) -> None:
    """Restrict imports to a small safe whitelist to reduce risks."""
    try:
        tree = ast.parse(code, mode="exec")
    except SyntaxError:
        # Let the execution step produce the proper traceback
        return
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                name = alias.name.split(".")[0]
                if name not in SAFE_IMPORTS:
                    raise ImportError(f"Import of module '{name}' is not allowed")
        elif isinstance(node, ast.ImportFrom):
            module = (node.module or "").split(".")[0]
            if module not in SAFE_IMPORTS:
                raise ImportError(f"Import from module '{module}' is not allowed")


def _extract_last_expr_result(code: str, exec_globals: Dict[str, Any], exec_locals: Dict[str, Any]) -> Tuple[Any, bool, Optional[str]]:
    """
    If the last statement is an expression, evaluate it and return:
    - value (possibly transformed to a JSON-serializable structure),
    - a flag indicating whether the value is a repr string (when JSON serialization failed),
    - an optional result_type tag (e.g., "plotly_figure").
    """
    try:
        tree = ast.parse(code, mode="exec")
        if not tree.body:
            return None, False, None
        last = tree.body[-1]
        if isinstance(last, ast.Expr):
            expr_code = compile(ast.Expression(last.value), filename="<user_code>", mode="eval")
            value = eval(expr_code, exec_globals, exec_locals)

            # Special handling for Plotly figures (duck-typed and module-checked)
            try:
                if value is not None and hasattr(value, "to_plotly_json"):
                    mod = getattr(value.__class__, "__module__", "")
                    if isinstance(mod, str) and mod.startswith("plotly."):
                        try:
                            fig_dict = value.to_plotly_json()
                        except Exception:
                            try:
                                fig_dict = value.to_dict()
                            except Exception:
                                fig_dict = None
                        if fig_dict is not None:
                            return fig_dict, False, "plotly_figure"
            except Exception:
                # If any error occurs during figure detection/serialization, fall through to generic handling
                pass

            # Matplotlib/Seaborn: detect and serialize to PNG base64
            try:
                # Lazy imports to avoid overhead if not needed
                try:
                    from matplotlib.figure import Figure as MplFigure  # type: ignore
                except Exception:
                    MplFigure = None  # type: ignore
                fig_obj = None
                # 1) Direct Matplotlib Figure
                if MplFigure is not None:
                    try:
                        if isinstance(value, MplFigure):
                            fig_obj = value
                    except Exception:
                        pass
                # 2) Seaborn/Matplotlib objects exposing .fig or .figure
                if fig_obj is None and hasattr(value, "fig"):
                    try:
                        fig_obj = getattr(value, "fig")
                    except Exception:
                        fig_obj = None
                if fig_obj is None and hasattr(value, "figure"):
                    try:
                        fig_obj = getattr(value, "figure")
                    except Exception:
                        fig_obj = None
                # 3) Axes -> get_figure()
                if fig_obj is None and hasattr(value, "get_figure"):
                    try:
                        fig_obj = value.get_figure()
                    except Exception:
                        fig_obj = None
                # 4) Generic objects with savefig
                if fig_obj is None and hasattr(value, "savefig"):
                    fig_obj = value
                if fig_obj is not None and hasattr(fig_obj, "savefig"):
                    buf = io.BytesIO()
                    try:
                        fig_obj.savefig(buf, format="png", bbox_inches="tight")
                        buf.seek(0)
                        img_b64 = base64.b64encode(buf.read()).decode("ascii")
                        return {"format": "png", "image_base64": img_b64}, False, "matplotlib_figure"
                    finally:
                        try:
                            import matplotlib.pyplot as _plt  # type: ignore
                            _plt.close(fig_obj)
                        except Exception:
                            pass
            except Exception:
                # If any error occurs during MPL/Seaborn detection/serialization, fall through to generic handling
                pass

            # Try to JSON serialize generic values; if fails, return repr and mark flag
            try:
                json.dumps(value)
                return value, False, None
            except Exception:
                return repr(value), True, None
        return None, False, None
    except Exception:
        # If extracting/evaluating last expression fails, ignore and let main exec/report handle
        return None, False, None


def _worker(code: str, q: mp.Queue) -> None:
    stdout = io.StringIO()
    stderr = io.StringIO()

    safe_globals: Dict[str, Any] = {"__builtins__": SAFE_BUILTINS}
    safe_locals: Dict[str, Any] = {}
    
    static_dir = Path(__file__).parent / "static"
    safe_globals["STATIC_DIR"] = str(static_dir)

    try:
        start = time.perf_counter()
        _validate_imports(code)
        # expose safe __import__
        SAFE_BUILTINS["__import__"] = _safe_import
        
        # Ensure static directory exists with absolute path
        static_dir = Path(__file__).parent / "static"
        static_dir.mkdir(exist_ok=True)
        
        # Configure Matplotlib headless backend (Agg)
        try:
            os.environ.setdefault("MPLBACKEND", "Agg")
            import matplotlib  # type: ignore
            try:
                matplotlib.use("Agg")
            except Exception:
                pass
        except Exception:
            pass
        with redirect_stdout(stdout), redirect_stderr(stderr):
            # First exec all code
            compiled = compile(code, filename="<user_code>", mode="exec")
            exec(compiled, safe_globals, safe_locals)
            # Then possibly evaluate last expression value
            result, is_repr, rtype = _extract_last_expr_result(code, safe_globals, safe_locals)
        end = time.perf_counter()
        q.put({
            "ok": True,
            "stdout": stdout.getvalue(),
            "stderr": stderr.getvalue(),
            "result": result,
            "result_is_repr": is_repr,
            "result_type": rtype,
            "error": None,
            "traceback": None,
            "timed_out": False,
            "exec_time_ms": int((end - start) * 1000),
        })
    except Exception:
        end = time.perf_counter()
        q.put({
            "ok": False,
            "stdout": stdout.getvalue(),
            "stderr": stderr.getvalue(),
            "result": None,
            "result_is_repr": False,
            "result_type": None,
            "error": f"{sys.exc_info()[0].__name__}: {sys.exc_info()[1]}",
            "traceback": traceback.format_exc(),
            "timed_out": False,
            "exec_time_ms": int((end - start) * 1000),
        })


def execute_code(code: str, timeout: float = 2.0) -> ExecutionResult:
    """
    Execute Python code in a separate process with restricted builtins and whitelisted imports.
    Captures stdout, stderr, last-expression result, and any error traceback. Enforces timeout.
    """
    if not isinstance(code, str):
        raise TypeError("code must be a string")
    if timeout <= 0:
        raise ValueError("timeout must be positive")

    q: mp.Queue = mp.Queue()
    p = mp.Process(target=_worker, args=(code, q))
    start = time.perf_counter()
    p.start()
    p.join(timeout)

    if p.is_alive():
        p.terminate()
        p.join(1)
        end = time.perf_counter()
        return ExecutionResult(
            ok=False,
            stdout="",
            stderr="",
            result=None,
            result_is_repr=False,
            result_type=None,
            error="Timed out",
            traceback=None,
            timed_out=True,
            exec_time_ms=int((end - start) * 1000),
        )

    try:
        data = q.get_nowait()
    except queue.Empty:
        # Process exited but no data. Treat as unknown error.
        end = time.perf_counter()
        return ExecutionResult(
            ok=False,
            stdout="",
            stderr="",
            result=None,
            result_is_repr=False,
            error="No result returned by executor",
            traceback=None,
            timed_out=False,
            exec_time_ms=int((end - start) * 1000),
        )

    return ExecutionResult(
        ok=bool(data.get("ok")),
        stdout=str(data.get("stdout", "")),
        stderr=str(data.get("stderr", "")),
        result=data.get("result"),
        result_is_repr=bool(data.get("result_is_repr", False)),
        result_type=data.get("result_type"),
        error=data.get("error"),
        traceback=data.get("traceback"),
        timed_out=bool(data.get("timed_out", False)),
        exec_time_ms=int(data.get("exec_time_ms", 0)),
    )
