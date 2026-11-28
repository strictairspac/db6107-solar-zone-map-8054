from fastapi import APIRouter, Depends

from src.config.resources import engine
from src.controllers.access import identity, operator
from src.controllers.claims import new_warranty
from src.schemas.claims import WarrantyEntry, WarrantyInput
from src.services import warranty

router = APIRouter(prefix="/warranty-batches", tags=["Retest claim"])


@router.get("", response_model=list[WarrantyEntry], dependencies=[Depends(identity)])
def list_batches():
    with engine.connect() as db:
        return warranty.list_entries(db)


@router.post("", response_model=WarrantyEntry, status_code=201)
def ingest(form: WarrantyInput, user=Depends(operator)):
    return new_warranty(form, user)
