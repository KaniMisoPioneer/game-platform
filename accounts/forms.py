from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.db import transaction

from .models import Player, PlayerProfile, PlayerRole, Role


class PlayerRegistrationForm(UserCreationForm):
    display_name = forms.CharField(
        max_length=50,
        label="Отображаемое имя"
    )

    class Meta:
        model = Player
        fields = ("username", "email")
        labels = {
            "username": "Логин",
            "email": "Email"
        }

    def save(self, commit=True):
        player = super().save(commit=False)

        if not commit:
            return player

        role = Role.objects.get(name="PLAYER")

        with transaction.atomic():
            player.save()

            PlayerProfile.objects.create(
                player=player,
                display_name=self.cleaned_data["display_name"]
            )

            PlayerRole.objects.create(
                player=player,
                role=role
            )

        return player