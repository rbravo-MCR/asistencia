import secrets


def generate_pin() -> str:
    """Genera un PIN criptográficamente aleatorio de 4 dígitos."""
    return f"{secrets.randbelow(10000):04d}"
