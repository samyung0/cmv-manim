"""Export ManimGX scenes to CMV films, the files Capy plays without running Python."""

from .interactive import interactive, interactive_view
from .live import gradient, live, slider

__version__ = "0.3.0"
__all__ = ["gradient", "interactive", "interactive_view", "live", "slider"]
