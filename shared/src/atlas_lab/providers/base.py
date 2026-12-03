"""A proposal is the only thing the runtime accepts from a model."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Proposal:
    kind: str
    name: str = ""
    arguments: dict = field(default_factory=dict)
    message: str = ""
    rationale: str = ""
    adapter: str = "fixture"

    def summary(self) -> str:
        if self.kind == "tool":
            return f"propose {self.name}"
        return f"{self.kind}: {self.message[:160]}"
