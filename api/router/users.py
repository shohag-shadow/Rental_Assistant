from typing import Annotated

from fastapi import APIRouter, Depends

from api.models.user.model import User
from api.models.user.schema import UserResponse
from api.auth.security import get_current_user

router = APIRouter(prefix="/users", tags=["Users"])


@router.get("/me", response_model=UserResponse)
async def read_users_me(current_user: Annotated[User, Depends(get_current_user)]):
    return current_user


@router.get("/protected-data")
async def get_protected_data(current_user: Annotated[User, Depends(get_current_user)]):
    return {
        "message": f"Authenticated as {current_user.username} (ID: {current_user.id})",
        "data": ["secret_alpha", "secret_beta"],
    }
