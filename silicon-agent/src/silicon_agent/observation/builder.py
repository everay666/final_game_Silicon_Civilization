"""Read a local view once; no access to global snapshots or writable world state."""
from collections.abc import Mapping
from ..contracts.observation import AgentObservation
from ..ports import WorldReadPort
from .visibility import VisibilityFilter


def parse_observation(source: Mapping[str, object], agent_id: str | None = None) -> AgentObservation:
    return AgentObservation.model_validate(VisibilityFilter().filter(source, agent_id))


def build_observation(world: WorldReadPort, agent_id: str) -> AgentObservation:
    return parse_observation(world.get_observation_source(agent_id), agent_id)
