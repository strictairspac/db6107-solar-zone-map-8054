from fastapi import APIRouter, Depends

from src.config.resources import engine
from src.controllers.access import identity, operator
from src.controllers.claims import confirm_screen, new_claim_list, open_screen
from src.schemas.claims import (
    ClaimConfirm, ClaimListEntry, ClaimListInput, ClaimScreenEntry,
)
from src.services import claims

router = APIRouter(prefix="/claim-lists", tags=["Retest claim"])


@router.get("", response_model=list[ClaimListEntry], dependencies=[Depends(identity)])
def list_claims():
    with engine.connect() as db:
        return claims.list_entries(db)


@router.post("", response_model=ClaimListEntry, status_code=201)
def open_claim(form: ClaimListInput, user=Depends(operator)):
    return new_claim_list(form, user)


@router.get("/{list_id}", response_model=ClaimListEntry, dependencies=[Depends(identity)])
def claim_detail(list_id: int):
    with engine.connect() as db:
        return claims.get_list(db, list_id)


@router.post("/{list_id}/screens", response_model=ClaimScreenEntry, status_code=201)
def next_screen(list_id: int, user=Depends(operator)):
    return open_screen(list_id, user)


@router.post("/{list_id}/screens/confirm", response_model=ClaimScreenEntry)
def confirm(list_id: int, form: ClaimConfirm, user=Depends(operator)):
    return confirm_screen(list_id, form, user)


@router.get("/{list_id}/screens", response_model=list[ClaimScreenEntry],
            dependencies=[Depends(identity)])
def claim_screens(list_id: int):
    with engine.connect() as db:
        return claims.screens(db, list_id)
