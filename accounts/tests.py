from django.test import TestCase
from django.urls import reverse

from accounts.models import Player, PlayerProfile, PlayerRole, Role


class AccountTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.player_role = Role.objects.get(name="PLAYER")
        cls.moderator_role = Role.objects.get(name="MODERATOR")
        cls.admin_role = Role.objects.get(name="ADMINISTRATOR")

        cls.player = Player.objects.create_user(
            username="test_player",
            email="player@test.local",
            password="TestPassword123!"
        )
        PlayerRole.objects.create(
            player=cls.player,
            role=cls.player_role
        )

        cls.moderator = Player.objects.create_user(
            username="test_moderator",
            email="moderator@test.local",
            password="TestPassword123!"
        )
        PlayerRole.objects.create(
            player=cls.moderator,
            role=cls.player_role
        )
        PlayerRole.objects.create(
            player=cls.moderator,
            role=cls.moderator_role
        )

        cls.admin = Player.objects.create_user(
            username="test_admin",
            email="admin@test.local",
            password="TestPassword123!"
        )
        PlayerRole.objects.create(
            player=cls.admin,
            role=cls.player_role
        )
        PlayerRole.objects.create(
            player=cls.admin,
            role=cls.admin_role
        )

    def test_registration_creates_player_profile_and_role(self):
        response = self.client.post(
            reverse("accounts:register"),
            {
                "username": "new_player",
                "email": "new@test.local",
                "display_name": "New Player",
                "password1": "StrongPassword123!",
                "password2": "StrongPassword123!",
            }
        )

        self.assertRedirects(
            response,
            reverse("accounts:login")
        )

        player = Player.objects.get(username="new_player")

        self.assertTrue(player.check_password("StrongPassword123!"))
        self.assertNotEqual(player.password, "StrongPassword123!")
        self.assertEqual(
            player.profile.display_name,
            "New Player"
        )
        self.assertTrue(
            PlayerRole.objects.filter(
                player=player,
                role=self.player_role
            ).exists()
        )

    def test_login_and_home_access(self):
        response = self.client.post(
            reverse("accounts:login"),
            {
                "username": "test_player",
                "password": "TestPassword123!",
            }
        )

        self.assertRedirects(
            response,
            reverse("accounts:home")
        )

        response = self.client.get(reverse("accounts:home"))
        self.assertEqual(response.status_code, 200)

    def test_invalid_login_is_rejected(self):
        response = self.client.post(
            reverse("accounts:login"),
            {
                "username": "test_player",
                "password": "WrongPassword123!",
            }
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.wsgi_request.user.is_authenticated)

    def test_admin_dashboard_access_for_admin_and_moderator(self):
        url = reverse("accounts:admin_dashboard")

        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(url).status_code, 200)

        self.client.force_login(self.moderator)
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_player_cannot_access_admin_dashboard(self):
        self.client.force_login(self.player)

        response = self.client.get(
            reverse("accounts:admin_dashboard")
        )

        self.assertEqual(response.status_code, 403)

    def test_admin_can_block_player(self):
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse(
                "accounts:block_player",
                args=[self.player.player_id]
            )
        )

        self.assertRedirects(
            response,
            reverse("accounts:admin_players")
        )

        self.player.refresh_from_db()
        self.assertTrue(self.player.is_blocked)

    def test_moderator_cannot_block_admin(self):
        self.client.force_login(self.moderator)

        response = self.client.post(
            reverse(
                "accounts:block_player",
                args=[self.admin.player_id]
            )
        )

        self.assertRedirects(
            response,
            reverse("accounts:admin_players")
        )

        self.admin.refresh_from_db()
        self.assertFalse(self.admin.is_blocked)

    def test_player_cannot_assign_roles(self):
        self.client.force_login(self.player)

        response = self.client.post(
            reverse(
                "accounts:manage_player_role",
                args=[self.moderator.player_id]
            ),
            {
                "action": "assign",
                "role_id": self.moderator_role.role_id,
            }
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(
            PlayerRole.objects.filter(
                player=self.moderator,
                role=self.admin_role
            ).exists()
        )
