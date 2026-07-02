"""Connector registry with auto-discovery support.

Manages registration and instantiation of platform connectors.
Scans the connectors/ directory for subdirectories containing
a connector.py module with a class that extends BaseConnector.
"""
from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Type

from .base import BaseConnector


class ConnectorRegistry:
    """Registry for managing and discovering platform connectors.

    Provides methods to manually register connectors, auto-discover
    connectors from subdirectories, and create connector instances
    from configuration.

    Usage:
        # Manual registration
        registry = ConnectorRegistry()
        registry.register("tidio", TidioConnector)

        # Auto-discovery
        registry.discover()

        # Create instance
        connector = registry.create("tidio", {"api_key": "..."})

        # List available
        print(registry.list_available())
    """

    def __init__(self):
        self._connectors: Dict[str, Type[BaseConnector]] = {}

    def register(self, name: str, connector_class: Type[BaseConnector]) -> None:
        """Register a connector class under the given name.

        Args:
            name: Unique identifier for this connector (e.g., "tidio", "demo").
            connector_class: The connector class (must extend BaseConnector).

        Raises:
            TypeError: If connector_class does not extend BaseConnector.
            ValueError: If name is already registered.
        """
        if not (isinstance(connector_class, type) and issubclass(connector_class, BaseConnector)):
            raise TypeError(
                f"Connector class must extend BaseConnector, got: {connector_class}"
            )
        if name in self._connectors:
            raise ValueError(
                f"Connector '{name}' is already registered "
                f"(existing: {self._connectors[name].__name__})"
            )
        self._connectors[name] = connector_class

    def get(self, name: str) -> Optional[Type[BaseConnector]]:
        """Get a registered connector class by name.

        Args:
            name: The connector name.

        Returns:
            The connector class, or None if not found.
        """
        return self._connectors.get(name)

    def discover(self, package_dir: Optional[str] = None) -> List[str]:
        """Auto-discover connectors in subdirectories.

        Scans the connectors/ directory (or the given path) for
        subdirectories that contain a connector.py module. Each
        module is imported and scanned for classes extending BaseConnector.

        Args:
            package_dir: Path to scan. Defaults to this file's directory.

        Returns:
            List of connector names that were discovered and registered.
        """
        if package_dir is None:
            package_dir = str(Path(__file__).parent)

        discovered: List[str] = []

        if not os.path.isdir(package_dir):
            return discovered

        for entry in sorted(os.listdir(package_dir)):
            entry_path = os.path.join(package_dir, entry)

            # Only look at directories
            if not os.path.isdir(entry_path):
                continue

            connector_file = os.path.join(entry_path, "connector.py")
            if not os.path.isfile(connector_file):
                continue

            # Build the module path relative to the connectors package
            module_name = f"connectors.{entry}.connector"

            try:
                # Ensure the parent package is importable
                if package_dir not in sys.path:
                    parent_dir = os.path.dirname(package_dir)
                    if parent_dir not in sys.path:
                        sys.path.insert(0, parent_dir)

                module = importlib.import_module(module_name)
            except Exception as exc:
                print(f"[ConnectorRegistry] Warning: Failed to import {module_name}: {exc}")
                continue

            # Find BaseConnector subclasses in the module
            for attr_name in dir(module):
                attr = getattr(module, attr_name)
                if (
                    isinstance(attr, type)
                    and issubclass(attr, BaseConnector)
                    and attr is not BaseConnector
                ):
                    if entry not in self._connectors:
                        self._connectors[entry] = attr
                        discovered.append(entry)
                        print(f"[ConnectorRegistry] Discovered connector: {entry} -> {attr.__name__}")

        return discovered

    def create(self, name: str, config: Dict[str, Any]) -> BaseConnector:
        """Create and return a connector instance.

        Args:
            name: The registered connector name.
            config: Configuration dictionary passed to the connector constructor.

        Returns:
            An initialized BaseConnector instance.

        Raises:
            KeyError: If the connector name is not registered.
        """
        connector_class = self._connectors.get(name)
        if connector_class is None:
            available = ", ".join(sorted(self._connectors.keys())) or "(none)"
            raise KeyError(
                f"Connector '{name}' not found. Available: {available}"
            )
        return connector_class(config)

    def list_available(self) -> List[str]:
        """List all registered connector names.

        Returns:
            Sorted list of registered connector names.
        """
        return sorted(self._connectors.keys())

    def unregister(self, name: str) -> bool:
        """Remove a connector from the registry.

        Args:
            name: The connector name to remove.

        Returns:
            True if removed, False if not found.
        """
        return self._connectors.pop(name, None) is not None

    def __contains__(self, name: str) -> bool:
        return name in self._connectors

    def __len__(self) -> int:
        return len(self._connectors)

    def __repr__(self) -> str:
        return f"ConnectorRegistry(connectors={self.list_available()})"
