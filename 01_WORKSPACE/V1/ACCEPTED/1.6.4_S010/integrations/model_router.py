import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests


class ModelRouter:
    """Selects models by capability, with optional prompt-level overrides."""

    DIRECTIVE_PATTERNS = (
        re.compile(
            r"(?im)^\s*model\[(?P<capability>[a-z0-9_.-]+)\]\s*[:=]\s*"
            r"(?P<model>[^\s#]+)\s*$"
        ),
        re.compile(
            r"(?im)^\s*(?P<capability>[a-z0-9_.-]+)_model\s*[:=]\s*"
            r"(?P<model>[^\s#]+)\s*$"
        ),
    )
    GLOBAL_DIRECTIVE = re.compile(
        r"(?im)^\s*(?:use\s+model|model)\s*[:=]\s*"
        r"(?P<model>[^\s#]+)\s*$"
    )

    def __init__(
        self,
        config_path: str = "models.json",
        ollama_url: str = "http://localhost:11434",
    ):
        self.config_path = Path(config_path)
        self.ollama_url = ollama_url.rstrip("/")
        self.config = self._load_config()
        self.models = self.config["models"]
        self.routes = self.config["routes"]
        self.aliases = self.config.get("aliases", {})
        self.default_capability = self.config.get(
            "default_capability",
            "general",
        )

    def _load_config(self) -> Dict[str, Any]:
        if not self.config_path.is_file():
            raise FileNotFoundError(
                f"Model router configuration not found: {self.config_path}"
            )

        with self.config_path.open("r", encoding="utf-8") as file:
            data = json.load(file)

        if not isinstance(data.get("models"), dict) or not data["models"]:
            raise ValueError("models.json must define a non-empty 'models' object.")

        if not isinstance(data.get("routes"), dict) or not data["routes"]:
            raise ValueError("models.json must define a non-empty 'routes' object.")

        return data

    def _canonical_model(self, value: str) -> str:
        candidate = value.strip()
        return str(self.aliases.get(candidate, candidate))

    def prompt_overrides(self, prompt: str) -> Dict[str, str]:
        overrides: Dict[str, str] = {}

        for pattern in self.DIRECTIVE_PATTERNS:
            for match in pattern.finditer(prompt or ""):
                capability = match.group("capability").lower()
                overrides[capability] = self._canonical_model(
                    match.group("model")
                )

        global_match = self.GLOBAL_DIRECTIVE.search(prompt or "")
        if global_match:
            overrides["*"] = self._canonical_model(
                global_match.group("model")
            )

        return overrides

    def _route_candidates(self, capability: str) -> List[str]:
        route = self.routes.get(capability)
        if route is None:
            route = self.routes.get(self.default_capability)

        if isinstance(route, str):
            return [self._canonical_model(route)]

        if isinstance(route, list):
            return [
                self._canonical_model(str(model))
                for model in route
                if str(model).strip()
            ]

        raise ValueError(
            f"No valid model route exists for capability '{capability}'."
        )

    def installed_models(self) -> Optional[set[str]]:
        """Return locally installed Ollama models, or None when unavailable."""
        try:
            response = requests.get(
                f"{self.ollama_url}/api/tags",
                timeout=(3, 8),
            )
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
        capability_key = (capability or self.default_capability).lower()
        overrides = self.prompt_overrides(prompt)

        override = overrides.get(capability_key) or overrides.get("*")
        candidates = (
            [override]
            if override
            else self._route_candidates(capability_key)
        )

        installed = self.installed_models() if require_installed else None

        if installed is None:
            # Ollama availability is checked by the client request itself.
            return candidates[0]

        for model in candidates:
            if model in installed:
                return model

        raise RuntimeError(
            f"No installed model is available for capability "
            f"'{capability_key}'. Candidates: {', '.join(candidates)}"
        )

    def describe_routes(self) -> Dict[str, List[str]]:
        result: Dict[str, List[str]] = {}
        for capability in self.routes:
            result[capability] = self._route_candidates(capability)
        return result
