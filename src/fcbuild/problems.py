"""Problems found in a config, reported all at once rather than one at a time."""

from __future__ import annotations

import difflib
from dataclasses import dataclass
from typing import Literal

Severity = Literal["error", "warning"]


@dataclass(frozen=True)
class ConfigProblem:
    severity: Severity
    location: str  # dotted path into the config, e.g. builds.enclosure.outputs[0].formats[1]
    message: str

    def __str__(self) -> str:
        return f"{self.severity}: {self.location}: {self.message}"


class ConfigError(Exception):
    """The config cannot be used. `unreadable` means it could not even be parsed."""

    def __init__(self, problems: list[ConfigProblem], unreadable: bool = False) -> None:
        super().__init__("; ".join(str(problem) for problem in problems))
        self.problems = problems
        self.unreadable = unreadable


def suggest(name: str, choices: list[str]) -> str:
    """A '; did you mean ...?' suffix when `name` is close to one of `choices`."""
    matches = difflib.get_close_matches(name, choices, n=1)
    return f"; did you mean '{matches[0]}'?" if matches else ""
