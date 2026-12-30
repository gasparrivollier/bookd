from fastapi import APIRouter, Depends

from bookd.auth import require_user
from bookd.models import User

router = APIRouter()


@router.get("/")
def home(user: User = Depends(require_user)) -> dict[str, str]:
    return {"page": "Inicio"}
