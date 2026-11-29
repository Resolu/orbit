"""Core UI contracts that are independent from the eventual UI Host."""

from orbit.core.ui.bridge import IUiBridge, UiBridge, UiBridgeError
from orbit.core.ui.version import ORBIT_UI_MAJOR, ORBIT_UI_VERSION

__all__ = ["ORBIT_UI_MAJOR", "ORBIT_UI_VERSION", "IUiBridge", "UiBridge", "UiBridgeError"]
