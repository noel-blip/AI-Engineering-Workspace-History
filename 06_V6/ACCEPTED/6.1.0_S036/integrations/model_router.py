from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests

from support.workspace_paths import MODELS_PATH


class ModelRouter:
    """Select a locally installed model from a fixed capability route.

    Natural-language requests cannot override model routing. This prevents a
    pasted log, source comment, or task sentence from silently changing the
    execution protocol. Model changes are explicit edits to models.json and are
    therefore release-reviewed configuration changes.
    """

    def __init__(
        self,
        config_path: str = str(MODELS_PATH),
        ollama_url: str = "http://localhost:11434",
    ) -> None:
        self.config_path = Path(config_path).resolve()
        self.ollama_url = ollama_url.rstrip("/")
        self.config = self._load_config()
        self.models = self.config["models"]
        self.routes = self.config["routes"]
        self.aliases = self.config.get("aliases", {})
        self.default_capability = self.config.get("default_capability", "investigation")

    def _load_config(self) -> Dict[str, Any]:
        if not self.config_path.is_file():
            raise FileNotFoundError(
                f"Model router configuration not found: {self.config_path}"
            )
        with self.config_path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
        if not isinstance(data.get("models"), dict) or not data["models"]:
            raise ValueError("models.json must define a non-empty 'models' object.")
        if not isinstance(data.get("routes"), dict) or not data["routes"]:
            raise ValueError("models.json must define a non-empty 'routes' object.")
        for capability, route in data["routes"].items():
            values = [route] if isinstance(route, str) else route
            if not isinstance(values, list) or not values:
                raise ValueError(f"Route {capability!r} must contain at least one model.")
            for model in values:
                canonical = str(data.get("aliases", {}).get(str(model), model))
                if canonical not in data["models"]:
                    raise ValueError(
                        f"Route {capability!r} references undefined model {canonical!r}."
                    )
        return data

    def _canonical_model(self, value: str) -> str:
        candidate = value.strip()
        return str(self.aliases.get(candidate, candidate))

    def _route_candidates(self, capability: str) -> List[str]:
        route = self.routes.get(capability)
        if route is None:
            route = self.routes.get(self.default_capability)
        if isinstance(route, str):
            return [self._canonical_model(route)]
        if isinstance(route, list):
            values = [
                self._canonical_model(str(model))
                for model in route
                if str(model).strip()
            ]
            if values:
                return values
        raise ValueError(f"No valid model route exists for capability {capability!r}.")

    def installed_models(self) -> Optional[set[str]]:
        """Return locally installed Ollama models, or None when Ollama is unavailable."""
        try:
            response = requests.get(f"{self.ollama_url}/api/tags", timeout=(3, 8))
            response.raise_for_status()
            payload = response.json()
        except (requests.RequestException, ValueError):
            return None
        installed = set()
        for item in payload.get("models", []):
            name = str(item.get("name") or item.get("model") or "").strip()
            if name:
                installed.add(name)
        return installed

    def resolve(
        self,
        capability: str,
        *,
        prompt: str = "",
        require_installed: bool = True,
    ) -> str:
        del prompt  # Natural-language content never controls routing in v6.
        capability_key = (capability or self.default_capability).lower()
        candidates = self._route_candidates(capability_key)
        installed = self.installed_models() if require_installed else None
        if installed is None:
            return candidates[0]
        for model in candidates:
            if model in installed:
                return model
        raise RuntimeError(
            f"No installed model is available for capability {capability_key!r}. "
            f"Candidates: {', '.join(candidates)}"
        )

    def describe_routes(self) -> Dict[str, List[str]]:
        return {
            capability: self._route_candidates(capability)
            for capability in self.routes
        }
