"""Export ManimGX scenes to CMV films, the files Capy plays without running Python."""

from .interactive import interactive
from .live import live, slider

__version__ = "0.3.0"
__all__ = ["interactive", "live", "slider"]
