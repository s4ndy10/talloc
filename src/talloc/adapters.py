"""Select a verified session adapter without querying unrelated harnesses."""

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import opencode
from .usage import Snapshot


@dataclass(frozen=True)
class Adapter:
    name: str
    diagnostic: Callable[[], str]
    current_session: Callable[[], str | None]
    fetch: Callable[[str, Path], Snapshot]


registry = {
    "opencode": Adapter("OpenCode", opencode.diagnostic, opencode.current_session, opencode.fetch),
}


def select(agent: str, session: str) -> tuple[str, str]:
    if agent:
        if agent not in registry:
            raise ValueError(f"Supported agents: {', '.join(registry)}")
        selected = session or registry[agent].current_session()
        if selected:
            return agent, selected
    elif session:
        if len(registry) == 1:
            return next(iter(registry)), session
        raise ValueError("Specify --agent when supplying a session ID.")
    else:
        active = [(key, sid) for key, adapter in registry.items()
                  if (sid := adapter.current_session())]
        if len(active) == 1:
            return active[0]
        if active:
            raise ValueError("Multiple active harnesses. Specify --agent.")
    raise ValueError("No active session. Supply --session <session-id>.")
