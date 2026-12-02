from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query

from src.cache import write_allowed
from src.enums import Role
from src.errors import Problem
from src.principal import current_user, require
from src.schemas.dispatches import DispatchInput, DispatchResult, WithdrawalInput, WithdrawalResult
from src.services import dispatches


router = APIRouter(prefix="/dispatches", tags=["Sample dispatches"])


@router.post("", response_model=DispatchResult, status_code=201)
def submit(
    data: DispatchInput,
    key: Annotated[str | None, Header(alias="Idempotency-Key", min_length=1, max_length=96)] = None,
    user=Depends(require(Role.ANALYST)),
):
    if not write_allowed(f"dispatch:{user['id']}", 20):
        raise Problem(429, "dispatch_limited", "Dispatch quota reached.")
    return dispatches.submit(data, user["id"], key)


@router.post("/withdrawals", response_model=WithdrawalResult, status_code=201)
def withdraw(data: WithdrawalInput, user=Depends(require(Role.ANALYST))):
    if not write_allowed(f"withdraw:{user['id']}", 20):
        raise Problem(429, "withdraw_limited", "Withdrawal quota reached.")
    return dispatches.withdraw(data, user["id"])


@router.get("", response_model=list[DispatchResult])
def list_dispatches(
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
    _user=Depends(current_user),
):
    return dispatches.list_dispatches(limit, offset)


@router.get("/{dispatch_id}", response_model=DispatchResult)
def detail(dispatch_id: UUID, _user=Depends(current_user)):
    return dispatches.detail(dispatch_id)
