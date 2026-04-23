"""Strategy auto-discovery and registration."""

from __future__ import annotations

import importlib
import logging
import pkgutil

from ccq.strategy.base import Strategy

logger = logging.getLogger(__name__)

# Global strategy registry: name -> Strategy class
_registry: dict[str, type[Strategy]] = {}


def register_strategy(cls: type[Strategy]) -> type[Strategy]:
    """Class decorator to register a strategy in the global registry."""
    # Instantiate temporarily to get the name
    # Use a simpler approach: just check for 'name' property
    name = cls.__dict__.get("name", None)
    if name is None:
        # Try to get it from an instance would fail since it's abstract
        # Use class name as fallback
        name = cls.__name__.lower().replace("strategy", "")
    if isinstance(name, property):
        # Can't get value from property on class, use class-level hint
        name = getattr(cls, "_registry_name", cls.__name__.lower().replace("strategy", ""))

    _registry[name] = cls
    logger.debug("Registered strategy: %s -> %s", name, cls.__name__)
    return cls


def get_strategy_class(name: str) -> type[Strategy] | None:
    """Look up a strategy class by name."""
    return _registry.get(name)


def list_strategies() -> dict[str, type[Strategy]]:
    """Return all registered strategies."""
    return dict(_registry)


def discover_builtin_strategies() -> None:
    """Import all modules under strategy/builtin/ to trigger registration."""
    import ccq.strategy.builtin as builtin_pkg

    for _importer, modname, _ispkg in pkgutil.iter_modules(builtin_pkg.__path__):
        try:
            importlib.import_module(f"ccq.strategy.builtin.{modname}")
            logger.debug("Discovered builtin strategy module: %s", modname)
        except Exception:
            logger.exception("Failed to load strategy module: %s", modname)
