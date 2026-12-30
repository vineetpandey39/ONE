"""ONE cross-floor library access. Registered packages stay outside channel folders.

No implicit worker, service startup, asset acquisition or provider calls. A new
lookup imports the installed adapter and checks its release manifest. Agents
choose whether their format is compatible before calling the renderer.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

_MOTION = Path("C:/Users/pc/Documents/LAO/video-toolchain/one_motion/__init__.py")


def _motion():
    if not _MOTION.is_file():
        raise FileNotFoundError("ONE motion package is not installed on this worker")
    spec = importlib.util.spec_from_file_location("one_motion", _MOTION)
    if spec is None or spec.loader is None:
        raise ImportError("Cannot load ONE motion package")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def catalog():
    """Read available shared capabilities without starting renderers."""
    result = {"motion": _motion().catalog()} if _MOTION.is_file() else {}
    path = Path("E:/ONE-Suite/one-company/floors/floor_04_media/lib/story62.py")
    if path.is_file():
        spec = importlib.util.spec_from_file_location("story62", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        result["storytelling_retention"] = module.catalog()
    return result


def render_motion(spec, frames, output, *, fps=30, width=1920):
    """Render one licensed, silent widescreen visual. No channel data crosses floors."""
    return _motion().render(spec, frames, output, fps, width)
