from pathlib import Path

from cryptography.fernet import Fernet
from dotenv import dotenv_values


ENV_PATH = Path(__file__).with_name(".env")


def get_cipher():
    key = dotenv_values(ENV_PATH).get("TOKEN_ENCRYPTION_KEY")
    if not key:
        raise RuntimeError("TOKEN_ENCRYPTION_KEY is missing from .env.")
    try:
        return Fernet(key.encode("ascii"))
    except ValueError:
        raise RuntimeError("TOKEN_ENCRYPTION_KEY in .env is invalid.") from None


def encrypt_access_token(access_token: str) -> bytes:
    return get_cipher().encrypt(access_token.encode("utf-8"))


def decrypt_access_token(encrypted_access_token: bytes) -> str:
    return get_cipher().decrypt(encrypted_access_token).decode("utf-8")
