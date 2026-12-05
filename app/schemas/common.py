from typing import Annotated

from fastapi import Path, Query
from pydantic import BaseModel, ConfigDict, Field

SQLITE_MAX_INT = 2**63 - 1
ResourceId = Annotated[int, Field(strict=True, ge=1, le=SQLITE_MAX_INT)]
PathId = Annotated[int, Path(ge=1, le=SQLITE_MAX_INT)]
FilterId = Annotated[int | None, Query(ge=1, le=SQLITE_MAX_INT)]
PageOffset = Annotated[int, Query(ge=0, le=SQLITE_MAX_INT)]
PageLimit = Annotated[int, Query(ge=1, le=100)]


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class OutputModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)
