from datetime import datetime, timedelta, timezone
from typing import Annotated

import jwt
from fastapi import Body, Depends, FastAPI, HTTPException, status
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from jwt.exceptions import InvalidTokenError
from pwdlib import PasswordHash
from pydantic import BaseModel, EmailStr

SECRET_KEY = "your-super-secret-key-change-this-in-production"
REFRESH_SECRET_KEY = "your-different-refresh-secret-key-change-this"
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 15
REFRESH_TOKEN_EXPIRE_DAYS = 7

app = FastAPI(title="FastAPI JWT Auth with Refresh Tokens")

password_hash = PasswordHash.recommended()
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="login")

# 3. Mock Database (Replace with SQLAlchemy, Tortoise, MongoDB, etc.)
fake_users_db: dict[str, dict] = {}


# 4. Pydantic Schemas
class UserCreate(BaseModel):
    username: str
    email: EmailStr
    password: str
    full_name: str | None = None


class UserResponse(BaseModel):
    username: str
    email: EmailStr
    full_name: str | None = None
    disabled: bool = False


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


# 5. Token & Password Utilities
def create_token(data: dict, secret_key: str, expires_delta: timedelta, token_type: str) -> str:
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + expires_delta
    to_encode.update({"exp": expire, "type": token_type})
    return jwt.encode(to_encode, secret_key, algorithm=ALGORITHM)


def create_token_pair(username: str) -> TokenPair:
    access_token = create_token(
        data={"sub": username},
        secret_key=SECRET_KEY,
        expires_delta=timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES),
        token_type="access",
    )
    refresh_token = create_token(
        data={"sub": username},
        secret_key=REFRESH_SECRET_KEY,
        expires_delta=timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS),
        token_type="refresh",
    )
    return TokenPair(access_token=access_token, refresh_token=refresh_token)


# 6. Dependency to Restrict Unauthenticated Access
async def get_current_user(token: Annotated[str, Depends(oauth2_scheme)]) -> UserResponse:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str | None = payload.get("sub")
        token_type: str | None = payload.get("type")

        # Reject if token is missing subject or is actually a refresh token
        if username is None or token_type != "access":
            raise credentials_exception
    except InvalidTokenError:
        raise credentials_exception

    user_dict = fake_users_db.get(username)
    if user_dict is None:
        raise credentials_exception

    user = UserResponse(**user_dict)
    if user.disabled:
        raise HTTPException(status_code=400, detail="Inactive user")
    return user


# 7. Public Endpoints (Signup, Login, Refresh)
@app.post("/signup", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def signup(user_in: UserCreate):
    if user_in.username in fake_users_db:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Username already registered",
        )

    fake_users_db[user_in.username] = {
        "username": user_in.username,
        "email": user_in.email,
        "full_name": user_in.full_name,
        "hashed_password": password_hash.hash(user_in.password),
        "disabled": False,
    }
    return UserResponse(**fake_users_db[user_in.username])


@app.post("/login", response_model=TokenPair)
async def login(form_data: Annotated[OAuth2PasswordRequestForm, Depends()]):
    user_dict = fake_users_db.get(form_data.username)
    if not user_dict or not password_hash.verify(form_data.password, user_dict["hashed_password"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return create_token_pair(username=user_dict["username"])


@app.post("/refresh", response_model=TokenPair)
async def refresh_tokens(refresh_token: Annotated[str, Body(embed=True)]):
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired refresh token",
    )
    try:
        payload = jwt.decode(refresh_token, REFRESH_SECRET_KEY, algorithms=[ALGORITHM])
        username: str | None = payload.get("sub")
        token_type: str | None = payload.get("type")

        # Ensure only a valid refresh token can be used here
        if username is None or token_type != "refresh":
            raise credentials_exception
    except InvalidTokenError:
        raise credentials_exception

    if username not in fake_users_db:
        raise credentials_exception

    # Issues a brand-new access + refresh token pair (Token Rotation)
    return create_token_pair(username=username)


# 8. Protected Endpoints (Restricted to Authenticated Users)
@app.get("/users/me", response_model=UserResponse)
async def read_users_me(current_user: Annotated[UserResponse, Depends(get_current_user)]):
    return current_user


@app.get("/protected-data")
async def get_protected_data(current_user: Annotated[UserResponse, Depends(get_current_user)]):
    return {
        "message": f"Hello {current_user.username}, you have access to protected data!",
        "secret_items": ["item_1", "item_2"],
    }
