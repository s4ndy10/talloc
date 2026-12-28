"""Shared contract for adapters providing complete, cumulative snapshots."""

from dataclasses import dataclass
from typing import NamedTuple


class Counters(NamedTuple):
    input: int
    output: int
    reasoning: int
    cache_read: int
    cache_write: int


@dataclass(frozen=True)
class Snapshot:
    agent: str
    session_hash: str
    totals: Counters
    messages: dict[str, Counters]

    @property
    def key(self) -> str:
        if not self.agent or ":" in self.agent:
            raise ValueError("Invalid adapter identifier.")
        return f"{self.agent}:{self.session_hash}"
