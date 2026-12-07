"""公共数据声明；标识和数值校验不是引擎的业务结算。"""
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


Identifier = Annotated[str, StringConstraints(strict=True, min_length=1, pattern=r"\S")]
NonNegativeFinite = Annotated[float, Field(strict=True, ge=0, allow_inf_nan=False)]
FiniteCoordinate = Annotated[float, Field(strict=True, allow_inf_nan=False)]


class ContractModel(BaseModel):
    """冻结属性赋值、拒绝额外字段；不承诺递归不可变或自动脱敏。"""

    model_config = ConfigDict(extra="forbid", frozen=True)
