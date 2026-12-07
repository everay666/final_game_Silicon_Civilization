"""Validate and detach an already-authorized local view; never infer LOS/permissions."""
from collections.abc import Mapping
from copy import deepcopy
from ..contracts.observation import AgentObservation


class VisibilityFilter:
    def filter(self, source: Mapping[str, object], observer_id: str | None = None) -> Mapping[str, object]:
        if not isinstance(source, Mapping):
            raise TypeError('expected backend-local mapping')
        parsed = AgentObservation.model_validate(deepcopy(dict(source)))
        if observer_id is not None and observer_id != parsed.self_state.id:
            raise ValueError('observer_id does not match self.id')
        return parsed.model_dump(mode='python', by_alias=True)
