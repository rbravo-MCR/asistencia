from django.contrib.auth.base_user import BaseUserManager


class UserManager(BaseUserManager):
    use_in_migrations = True

    def normalize_identifier(self, email):
        if not email or not email.strip():
            raise ValueError("El correo electrónico es obligatorio.")

        return self.normalize_email(email.strip()).casefold()

    def create_user(self, email, password=None, **extra_fields):
        email = self.normalize_identifier(email)

        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)

        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)

        if extra_fields["is_staff"] is not True:
            raise ValueError("El superusuario requiere is_staff=True.")

        if extra_fields["is_superuser"] is not True:
            raise ValueError("El superusuario requiere is_superuser=True.")

        if not password:
            raise ValueError("La contraseña es obligatoria.")

        return self.create_user(email, password, **extra_fields)
