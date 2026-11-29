import os
import time

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

_hasher = PasswordHasher()
SECRET = os.getenv("JWT_SECRET", "dev-insecure-secret-change-me")
TOKEN_SECONDS = 60 * 60 * 24 * 30


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(hashed: str, password: str) -> bool:
    try:
        return _hasher.verify(hashed, password)
    except VerifyMismatchError:
        return False


def create_token(player_id: str) -> str:
    return jwt.encode({"sub": player_id, "exp": int(time.time()) + TOKEN_SECONDS}, SECRET, algorithm="HS256")


def read_token(token: str) -> str | None:
    try:
        return str(jwt.decode(token, SECRET, algorithms=["HS256"])["sub"])
    except jwt.PyJWTError:
        return None
