"""Profile-only HTTP contract for explicit, single-shot model decisions."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

RequestIdentifier = Annotated[str, Field(min_length=1, max_length=80, pattern=r"^[a-zA-Z0-9_-]+$")]
ProfileName = Annotated[str, Field(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")]


class ModelStepRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    run_id: RequestIdentifier
    agent_id: RequestIdentifier
    request_id: RequestIdentifier
    profile: ProfileName = "default"
    mode: Literal["preview", "suggest", "submit"] = "preview"
    confirm_network: bool = False
    ttl_ticks: Literal[200] = 200

    @field_validator("ttl_ticks", mode="before")
    @classmethod
    def strict_ttl(cls, value):
        if type(value) is not int:
            raise ValueError("ttl_ticks must be the integer 200")
        return value

    @model_validator(mode="after")
    def consent(self):
        if self.mode == "preview" and self.confirm_network:
            raise ValueError("preview forbids confirm_network=True")
        if self.mode != "preview" and not self.confirm_network:
            raise ValueError("suggest/submit require confirm_network=True")
        if type(self.ttl_ticks) is not int:
            raise ValueError("ttl_ticks must be the integer 200")
        return self
