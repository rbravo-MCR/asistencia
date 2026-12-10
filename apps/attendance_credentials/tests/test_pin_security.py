from django.test import SimpleTestCase, override_settings

from apps.attendance_credentials.services.generate_pin import generate_pin
from apps.attendance_credentials.services.hash_pin import (
    hash_pin,
    verify_pin_hash,
)
from apps.attendance_credentials.services.pin_lookup import build_pin_lookup


class PinSecurityTests(SimpleTestCase):
    def test_generated_pin_has_four_digits(self):
        for _ in range(100):
            pin = generate_pin()

            self.assertEqual(len(pin), 4)
            self.assertTrue(pin.isascii())
            self.assertTrue(pin.isdigit())

    def test_pin_hash_is_not_plain_text(self):
        pin = "0385"

        encoded = hash_pin(pin)

        self.assertNotEqual(encoded, pin)
        self.assertTrue(encoded.startswith("argon2$"))

    def test_correct_pin_is_verified(self):
        encoded = hash_pin("0385")

        self.assertTrue(verify_pin_hash("0385", encoded))

    def test_incorrect_pin_is_rejected(self):
        encoded = hash_pin("0385")

        self.assertFalse(verify_pin_hash("0386", encoded))

    @override_settings(ATTENDANCE_PIN_PEPPER="test-key-not-for-production")
    def test_pin_lookup_is_deterministic(self):
        first = build_pin_lookup("0385")
        second = build_pin_lookup("0385")

        self.assertEqual(first, second)
        self.assertEqual(len(first), 64)

    @override_settings(ATTENDANCE_PIN_PEPPER="test-key-not-for-production")
    def test_different_pins_have_different_lookups(self):
        first = build_pin_lookup("0385")
        second = build_pin_lookup("0386")

        self.assertNotEqual(first, second)

    @override_settings(ATTENDANCE_PIN_PEPPER="test-key-not-for-production")
    def test_invalid_pin_is_rejected(self):
        invalid_pins = [
            "",
            "123",
            "12345",
            "abcd",
            "12a4",
            "\uff11\uff12\uff13\uff14",
        ]

        for pin in invalid_pins:
            with self.subTest(pin=pin):
                with self.assertRaises(ValueError):
                    build_pin_lookup(pin)
