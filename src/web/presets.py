"""Web preset re-export delegating to the canonical src.models.presets module."""

from src.models.presets import load_building_presets

__all__ = ["load_building_presets"]
