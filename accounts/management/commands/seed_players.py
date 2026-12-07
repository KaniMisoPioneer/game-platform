from faker import Faker

from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import Player, PlayerProfile, Role, PlayerRole


class Command(BaseCommand):
    help = "Generate test players and their profiles"

    def add_arguments(self, parser):
        parser.add_argument("--count", type=int, default=1000)
        parser.add_argument("--moderators", type=int, default=5)
        parser.add_argument("--seed", type=int, default=42)
        parser.add_argument(
            "--password",
            default="TestPassword123!"
        )

    def handle(self, *args, **options):
        count = options["count"]
        moderators = options["moderators"]
        seed = options["seed"]
        password = options["password"]

        if count < 1:
            raise CommandError("Count must be positive")

        if moderators < 0 or moderators + 1 > count:
            raise CommandError("Invalid number of moderators")

        roles = {
            role.name: role
            for role in Role.objects.filter(
                name__in=[
                    "PLAYER",
                    "MODERATOR",
                    "ADMINISTRATOR"
                ]
            )
        }

        required_roles = {
            "PLAYER",
            "MODERATOR",
            "ADMINISTRATOR"
        }

        missing_roles = required_roles - roles.keys()

        if missing_roles:
            raise CommandError(
                f"Missing roles: {', '.join(sorted(missing_roles))}"
            )

        fake = Faker("ru_RU")
        fake.seed_instance(seed)

        specifications = []

        for index in range(count):
            if index == 0:
                username = "seed_admin"
                role_name = "ADMINISTRATOR"

            elif index <= moderators:
                username = f"seed_moderator_{index:03d}"
                role_name = "MODERATOR"

            else:
                player_number = index - moderators
                username = f"seed_player_{player_number:06d}"
                role_name = "PLAYER"

            specifications.append({
                "username": username,
                "email": f"{username}@example.test",
                "display_name": fake.name()[:50],
                "description": fake.text(max_nb_chars=180),
                "role": role_name,
            })

        usernames = [
            specification["username"]
            for specification in specifications
        ]

        existing_usernames = set(
            Player.objects.filter(
                username__in=usernames
            ).values_list("username", flat=True)
        )

        players_to_create = []

        for specification in specifications:
            if specification["username"] in existing_usernames:
                continue

            role_name = specification["role"]

            players_to_create.append(
                Player(
                    username=specification["username"],
                    email=specification["email"],
                    password=make_password(password),
                    is_staff=role_name in {
                        "MODERATOR",
                        "ADMINISTRATOR"
                    },
                    is_superuser=role_name == "ADMINISTRATOR",
                )
            )

        with transaction.atomic():
            Player.objects.bulk_create(
                players_to_create,
                batch_size=500
            )

            players = list(
                Player.objects.filter(
                    username__in=usernames
                )
            )

            specifications_by_username = {
                specification["username"]: specification
                for specification in specifications
            }

            player_ids = [player.pk for player in players]

            existing_profiles = set(
                PlayerProfile.objects.filter(
                    player_id__in=player_ids
                ).values_list("player_id", flat=True)
            )

            profiles_to_create = []

            role_assignments = []

            for player in players:
                specification = specifications_by_username[
                    player.username
                ]

                if player.pk not in existing_profiles:
                    profiles_to_create.append(
                        PlayerProfile(
                            player=player,
                            display_name=specification["display_name"],
                            description=specification["description"],
                        )
                    )

                role_assignments.append(
                    PlayerRole(
                        player=player,
                        role=roles["PLAYER"]
                    )
                )

                role_name = specification["role"]

                if role_name != "PLAYER":
                    role_assignments.append(
                        PlayerRole(
                            player=player,
                            role=roles[role_name]
                        )
                    )

            PlayerProfile.objects.bulk_create(
                profiles_to_create,
                batch_size=500
            )

            PlayerRole.objects.bulk_create(
                role_assignments,
                batch_size=1000,
                ignore_conflicts=True
            )

        self.stdout.write(
            self.style.SUCCESS(
                f"Players created: {len(players_to_create)}"
            )
        )

        self.stdout.write(
            self.style.SUCCESS(
                f"Profiles created: {len(profiles_to_create)}"
            )
        )

        self.stdout.write(
            self.style.SUCCESS(
                f"Players already existed: {len(existing_usernames)}"
            )
        )
