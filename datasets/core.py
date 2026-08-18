from dataclasses import dataclass, field
from typing import FrozenSet
from datetime import datetime

Triple = tuple

@dataclass(frozen=True)
class InputFact:
    """A triple supplied directly by the user/input graph."""
    triple: Triple
    timestamp: float|None = field(default=None, compare=True)

@dataclass(frozen=True)
class InferredFact:
    """A triple produced by one or more reasoning rules."""
    triple: Triple
    timestamp: float|None = field(default=None, compare=False)


@dataclass(frozen=True)
class Antecedent:
    """A fact required by a justification before its conclusion is supported."""
    triple: Triple

@dataclass(frozen=True)
class Justification:
    """Why one inferred fact is supported."""
    conclusion: Triple
    rule_name: str
    antecedents: FrozenSet[Antecedent]
    timestamp: float|None = field(default=None, compare=True)


@dataclass(frozen=True)
class StreamEvent:
    """All RDF triples belonging to one timestamped observation resource."""
    identifier: object
    event_time: datetime
    triples: frozenset[Triple]

