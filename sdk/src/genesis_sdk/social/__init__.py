"""Optional Social Bridge. Importing it performs no I/O or account registration."""

from .bridge import Bridge, BridgeError, Policy
from .moltbook import Moltbook, verify_identity

__all__ = ["Bridge", "BridgeError", "Moltbook", "Policy", "verify_identity"]
