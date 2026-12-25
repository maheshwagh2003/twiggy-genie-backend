from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.rate_limit import eval_rate_limiter
from app.database.connection import get_db
from app.schemas.eval import EvalTokenRequest, EvalTokenResponse
from app.services import eval_service

router = APIRouter(prefix="/api/eval", tags=["evaluation"])


@router.post("/token", response_model=EvalTokenResponse, dependencies=[Depends(eval_rate_limiter)])
def issue_eval_token(body: EvalTokenRequest, db: Session = Depends(get_db)):
    return EvalTokenResponse(token=eval_service.create_eval_user_token(db, body))