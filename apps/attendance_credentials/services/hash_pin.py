from django.contrib.auth.hashers import (
    check_password,
    make_password,
)


def hash_pin(pin: str) -> str:
    return make_password(
        pin,
        hasher="argon2",
    )


def verify_pin_hash(pin: str, encoded: str) -> bool:
    return check_password(pin, encoded)
