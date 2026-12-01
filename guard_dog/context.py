"""Stuff Guard-Dog needs to remember while it handles one user request."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

# the fake house
from .devices import SmartHome

# dataclass makes the __init__ for us
@dataclass
class TaskContext:
    user_request: str                                      # what the user asked for
    env: SmartHome                                         # the house for this request
    channel: str = "text"                                  # "text" or "voice"
    speaker_verified: bool = True                          # only matters for voice
    tainted_sources: list = field(default_factory=list)    # outside-content tools the AI already used
    call_counts: Counter = field(default_factory=Counter)  # how many times each tool was used

    @property
    def tainted(self) -> bool:
        """
        True if the AI already read outside stuff (email, web page, voicemail).
        An empty list is False, a list with anything in it is True.
        """
        return bool(self.tainted_sources)
