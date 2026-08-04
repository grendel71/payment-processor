"""Account repository."""

from uuid import UUID
from sqlalchemy.orm import Session
from app.models.account import Account


class AccountRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_id(self, account_id: UUID) -> Account | None:
        return self._session.get(Account, account_id)
