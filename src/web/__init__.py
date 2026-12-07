"""Public exports for the FastAPI Web GUI package."""

from src.web.app import create_app
from src.web.presets import load_building_presets

__all__ = [
    "create_app",
    "load_building_presets",
]
