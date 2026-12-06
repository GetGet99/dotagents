"""Shared exception hierarchy for dotagents."""

from __future__ import annotations


class DotagentsError(ValueError):
    """Base class for expected dotagents failures; the CLI maps these to exit code 2."""


class ConfigError(DotagentsError):
    """Raised for invalid configuration or source registration."""


class ContentError(DotagentsError):
    """Raised for invalid or conflicting rule/skill content."""


class ExportError(DotagentsError):
    """Raised for invalid export destinations, plans, or manifests."""


class CompletionError(DotagentsError):
    """Raised when an rc file cannot be read or written."""
