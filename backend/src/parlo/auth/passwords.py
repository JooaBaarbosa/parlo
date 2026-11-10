from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

_hasher = PasswordHasher()
# Verified when the username is wrong or no hash is configured, so timing does not reveal which.
_DUMMY_HASH = _hasher.hash("parlo-dummy-password")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except VerificationError, InvalidHashError:
        return False


def verify_against_dummy(password: str) -> bool:
    """Burn the same time as a real check and always answer False."""
    verify_password(password, _DUMMY_HASH)
    return False
