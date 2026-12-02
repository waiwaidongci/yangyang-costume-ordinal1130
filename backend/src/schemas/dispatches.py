from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from src.domain.algorithm import GRADES
from src.enums import DispatchState

GarmentId = Annotated[str, Field(min_length=1, max_length=48, pattern=r"^[A-Za-z0-9._-]+$")]


class SampleItem(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)
    id: GarmentId
    grade: Literal[*GRADES]
    inclusion_probability: float = Field(gt=0, le=1)


class DispatchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sample: list[SampleItem] = Field(max_length=5000)


class WithdrawalInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: list[GarmentId] = Field(min_length=1, max_length=5000)


class DispatchItem(BaseModel):
    id: str
    weight: float


class DispatchResult(BaseModel):
    id: UUID
    seq: int
    state: DispatchState
    items: list[DispatchItem] | None
    intervals: dict[str, list[float]] | None
    created_at: datetime


class WithdrawalResult(BaseModel):
    withdrawn: list[str]
    skipped: list[str]
