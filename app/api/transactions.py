"""Transaction API routes.

Routes stay thin: parse request, call TransactionService, commit, serialize.
All domain rules live in the service layer.
"""
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.api.deps import DbDep, IdempotencyKeyDep
from app.schemas.transaction import TransactionCreate, TransactionResponse, SyncResponse
from app.services.transaction import TransactionService

router = APIRouter(prefix="/transactions", tags=["transactions"])


@router.post("", response_model=TransactionResponse, status_code=status.HTTP_201_CREATED)
def create_transaction(
    payload: TransactionCreate,
    response: Response,
    db: Session = DbDep,
    idempotency_key: str = IdempotencyKeyDep,
) -> TransactionResponse:
    svc = TransactionService(db)
    transaction, newly_created = svc.create_transaction(
        account_id=payload.account_id,
        idempotency_key=idempotency_key,
        source=payload.source,
        external_id=payload.external_id,
        amount=payload.amount,
        currency=payload.currency,
        category=payload.category,
        description=payload.description,
        posted_at=payload.posted_at,
    )
    db.commit()
    response.status_code = (
        status.HTTP_201_CREATED if newly_created else status.HTTP_200_OK
    )
    # Re-read so the response reflects committed state
    fresh = svc.get_transaction(transaction.id)
    return TransactionResponse.model_validate(fresh)


@router.get("/{transaction_id}", response_model=TransactionResponse)
def get_transaction(transaction_id: UUID, db: Session = DbDep) -> TransactionResponse:
    transaction = TransactionService(db).get_transaction(transaction_id)
    return TransactionResponse.model_validate(transaction)


@router.post("/sync", response_model=SyncResponse)
def sync_transactions(
    db: Session = DbDep,
    idempotency_key: str = IdempotencyKeyDep,
) -> SyncResponse:
    """Stub Plaid sync endpoint.
    
    In production, would accept account_id in request body.
    For now, uses the default seeded account.
    """
    from uuid import UUID as _UUID
    default_account_id = _UUID("550e8400-e29b-41d4-a716-446655440001")
    
    svc = TransactionService(db)
    result = svc.sync_transactions(
        account_id=default_account_id,
        idempotency_key=idempotency_key,
    )
    db.commit()
    return SyncResponse(**result)
