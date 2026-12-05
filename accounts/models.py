from django.db import models
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager


class PlayerManager(BaseUserManager):
    def create_user(self, username, email, password=None, **extra_fields):
        if not username:
            raise ValueError("Username is required")

        if not email:
            raise ValueError("Email is required")

        email = self.normalize_email(email)

        player = self.model(
            username=username,
            email=email,
            **extra_fields
        )

        player.set_password(password)
        player.save(using=self._db)

        return player

    def create_superuser(self, username, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)

        return self.create_user(
            username,
            email,
            password,
            **extra_fields
        )


class Player(AbstractBaseUser):
    player_id = models.BigAutoField(primary_key=True)

    username = models.CharField(max_length=32, unique=True)
    email = models.EmailField(max_length=254, unique=True)

    password = models.CharField(
        max_length=255,
        db_column="password_hash"
    )

    registered_at = models.DateTimeField(auto_now_add=True)
    is_blocked = models.BooleanField(default=False)
    is_staff = models.BooleanField(default=False)

    objects = PlayerManager()

    USERNAME_FIELD = "username"
    REQUIRED_FIELDS = ["email"]

    @property
    def is_active(self):
        return not self.is_blocked

    class Meta:
        db_table = "player"

    def __str__(self):
        return self.username

