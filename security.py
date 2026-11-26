

import hashlib
import secrets
from pwdlib import PasswordHash


# Uses the library's recommended password-hashing settings.
password_hasher = PasswordHash.recommended()


# ============================================================
# HASH PASSWORD
# Used when creating an account or changing a password.
# ============================================================

def hash_password(password: str) -> str:
    return password_hasher.hash(password)


# ============================================================
# VERIFY PASSWORD
# Used during login to compare the entered password
# against the stored password hash.
# ============================================================

def verify_password(
    plain_password: str,
    stored_password_hash: str,
) -> bool:
    return password_hasher.verify(
        plain_password,
        stored_password_hash,
    )


# ============================================================
# GENERATE SESSION TOKEN
# The browser receives this random token in an HttpOnly cookie.
# ============================================================

def generate_session_token() -> str:
    return secrets.token_urlsafe(32)


# ============================================================
# HASH SESSION TOKEN
# Only this hash is stored in AuthSession.token_hash.
# ============================================================

def hash_session_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()



# ============================================================
# PASSWORD RESET TOKENS
# Email receives the raw token; the database stores its hash.
# ============================================================

def generate_password_reset_token() -> str:
    return secrets.token_urlsafe(32)


def hash_password_reset_token(token: str) -> str:
    # Separate reset-token hashes from session-token hashes.
    value = f"password-reset:{token}"

    return hashlib.sha256(
        value.encode("utf-8")
    ).hexdigest()