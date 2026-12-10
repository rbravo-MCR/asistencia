import hashlib
import hmac

from django.conf import settings


def build_pin_lookup(pin: str) -> str:
    """Genera un índice HMAC para localizar un PIN sin almacenarlo directamente."""

    if len(pin) != 4 or not pin.isascii() or not pin.isdigit():
        raise ValueError("El PIN debe contener exactamente cuatro dígitos.")

    pepper = settings.ATTENDANCE_PIN_PEPPER

    if not pepper:
        raise ValueError("La clave de protección del PIN no está configurada.")

    return hmac.new(
        pepper.encode("utf-8"),
        pin.encode("ascii"),
        hashlib.sha256,
    ).hexdigest()
