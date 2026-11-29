"""Orbit SDK — the public contract exposed to plugins.

The SDK is the only way plugins talk to the Core (ARCH-002). It never imports
``orbit.core`` internals and must stay independently installable.
"""
