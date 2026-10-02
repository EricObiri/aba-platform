"""Pickup codes: 6 random digits, stored only as a peppered hash."""
import hashlib
import hmac
import secrets


def new_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_code(code: str, ride_id: str, pepper: str) -> str:
    return hmac.new(pepper.encode(), f"{ride_id}:{code}".encode(), hashlib.sha256).hexdigest()


def code_matches(code: str, ride_id: str, pepper: str, stored_hash: str | None) -> bool:
    if not stored_hash or not code.isdigit() or len(code) != 6:
        return False
    return hmac.compare_digest(hash_code(code, ride_id, pepper), stored_hash)
