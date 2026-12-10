"""Unit and web integration tests for the SplitLedger Expense Splitter website."""

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import ExpenseGroup
from .services import (
    calculate_equal_shares,
    calculate_percentage_shares,
    simplify_debts,
)

User = get_user_model()


class ServicesTestCase(TestCase):
    def test_calculate_equal_shares_distributes_remainder_cents(self):
        shares = calculate_equal_shares(Decimal("100.00"), [1, 2, 3])
        self.assertEqual(
            shares,
            {
                1: Decimal("33.34"),
                2: Decimal("33.33"),
                3: Decimal("33.33"),
            },
        )
        self.assertEqual(sum(shares.values()), Decimal("100.00"))

    def test_calculate_percentage_shares_largest_remainder(self):
        shares = calculate_percentage_shares(
            Decimal("10.00"),
            {1: Decimal("33.33"), 2: Decimal("33.33"), 3: Decimal("33.34")},
        )
        self.assertEqual(sum(shares.values()), Decimal("10.00"))
        self.assertEqual(shares[1], Decimal("3.33"))
        self.assertEqual(shares[2], Decimal("3.33"))
        self.assertEqual(shares[3], Decimal("3.34"))

    def test_calculate_percentage_shares_requires_100_percent(self):
        with self.assertRaises(ValueError):
            calculate_percentage_shares(
                Decimal("50.00"),
                {1: Decimal("40.00"), 2: Decimal("50.00")},
            )

    def test_simplify_debts_minimizes_transactions(self):
        transfers = simplify_debts(
            {
                1: Decimal("20.00"),
                2: Decimal("0.00"),
                3: Decimal("-20.00"),
            }
        )
        self.assertEqual(
            transfers,
            [{"from_user_id": 3, "to_user_id": 1, "amount": Decimal("20.00")}],
        )

    def test_simplify_debts_multi_party(self):
        transfers = simplify_debts(
            {
                1: Decimal("30.00"),
                2: Decimal("10.00"),
                3: Decimal("-25.00"),
                4: Decimal("-15.00"),
            }
        )
        total_transferred = sum(t["amount"] for t in transfers)
        self.assertEqual(total_transferred, Decimal("40.00"))
        self.assertLessEqual(len(transfers), 3)


class WebInterfaceTestCase(TestCase):
    def setUp(self):
        self.alice = User.objects.create_user(username="alice", password="StrongPassword123!")
        self.bob = User.objects.create_user(username="bob", password="StrongPassword123!")
        self.outsider = User.objects.create_user(username="outsider", password="StrongPassword123!")

    def test_landing_page_and_signup_flow(self):
        home_resp = self.client.get(reverse("web-home"))
        self.assertEqual(home_resp.status_code, 200)
        self.assertContains(home_resp, "FairShare")
        self.assertNotContains(home_resp, "API Docs")

        signup_resp = self.client.post(
            reverse("web-signup"),
            {
                "username": "charlie",
                "email": "charlie@example.com",
                "password1": "StrongPassword123!",
                "password2": "StrongPassword123!",
            },
        )
        self.assertRedirects(signup_resp, reverse("web-home"))
        dashboard = self.client.get(reverse("web-home"))
        self.assertContains(dashboard, "Your Expense Groups")

    def test_group_expense_and_settlement_web_flow(self):
        self.client.force_login(self.alice)

        # Create group
        create_resp = self.client.post(
            reverse("web-group-create"),
            {"name": "Beach Weekend", "currency": "usd", "description": "Fun trip"},
        )
        group = ExpenseGroup.objects.get(name="Beach Weekend")
        self.assertRedirects(create_resp, reverse("web-group-detail", args=[group.id]))

        # Add Bob
        self.client.post(
            reverse("web-group-add-member", args=[group.id]),
            {"username": "bob"},
        )
        self.assertTrue(group.members.filter(id=self.bob.id).exists())

        # Log equal expense ($50.00 paid by Alice, split between Alice & Bob)
        exp_resp = self.client.post(
            reverse("web-expense-create", args=[group.id]),
            {
                "title": "Hotel",
                "amount": "50.00",
                "paid_by": self.alice.id,
                "split_type": "equal",
                "expense_date": "2026-12-10",
                "participants": [self.alice.id, self.bob.id],
            },
        )
        self.assertRedirects(exp_resp, reverse("web-group-detail", args=[group.id]))

        detail = self.client.get(reverse("web-group-detail", args=[group.id]))
        self.assertContains(detail, "25.00 USD")
        self.assertContains(detail, reverse("web-group-history", args=[group.id]))

        # Dedicated group history page lists the expense
        grp_history = self.client.get(reverse("web-group-history", args=[group.id]))
        self.assertEqual(grp_history.status_code, 200)
        self.assertContains(grp_history, "Hotel")

        # Global history page lists the expense too
        all_history = self.client.get(reverse("web-history"))
        self.assertEqual(all_history.status_code, 200)
        self.assertContains(all_history, "Hotel")

        # Cannot remove member with non-zero balance
        self.client.post(reverse("web-group-remove-member", args=[group.id, self.bob.id]))
        self.assertTrue(group.members.filter(id=self.bob.id).exists())

        # Mark settled
        settle_resp = self.client.post(
            reverse("web-settlement-create", args=[group.id]),
            {
                "payer": self.bob.id,
                "payee": self.alice.id,
                "amount": "25.00",
                "note": "Settled via cash",
            },
        )
        self.assertRedirects(settle_resp, reverse("web-group-detail", args=[group.id]))
        detail_after = self.client.get(reverse("web-group-detail", args=[group.id]))
        self.assertContains(detail_after, "Everyone is settled up!")

        # Can remove member once settled
        self.client.post(reverse("web-group-remove-member", args=[group.id, self.bob.id]))
        self.assertFalse(group.members.filter(id=self.bob.id).exists())

        # Outsider cannot view group page
        self.client.force_login(self.outsider)
        self.assertEqual(
            self.client.get(reverse("web-group-detail", args=[group.id])).status_code,
            404,
        )

    def test_exact_and_percentage_splits_in_web_form(self):
        group = ExpenseGroup.objects.create(name="Road Trip", currency="USD", created_by=self.alice)
        group.members.add(self.alice, self.bob)
        self.client.force_login(self.alice)

        # Exact split
        exact_resp = self.client.post(
            reverse("web-expense-create", args=[group.id]),
            {
                "title": "Gas",
                "amount": "40.00",
                "paid_by": self.alice.id,
                "split_type": "exact",
                "expense_date": "2026-12-10",
                f"exact_{self.alice.id}": "15.00",
                f"exact_{self.bob.id}": "25.00",
            },
        )
        self.assertRedirects(exact_resp, reverse("web-group-detail", args=[group.id]))

        # Percentage split
        pct_resp = self.client.post(
            reverse("web-expense-create", args=[group.id]),
            {
                "title": "Snacks",
                "amount": "20.00",
                "paid_by": self.bob.id,
                "split_type": "percentage",
                "expense_date": "2026-12-10",
                f"pct_{self.alice.id}": "25.00",
                f"pct_{self.bob.id}": "75.00",
            },
        )
        self.assertRedirects(pct_resp, reverse("web-group-detail", args=[group.id]))
        detail = self.client.get(reverse("web-group-history", args=[group.id]))
        self.assertContains(detail, "Gas")
        self.assertContains(detail, "Snacks")

    def test_add_unregistered_friend_creates_guest_member(self):
        group = ExpenseGroup.objects.create(name="Dinner", currency="USD", created_by=self.alice)
        group.members.add(self.alice)
        self.client.force_login(self.alice)

        resp = self.client.post(
            reverse("web-group-add-member", args=[group.id]),
            {"username": "Zara"},
        )
        self.assertRedirects(resp, reverse("web-group-detail", args=[group.id]))
        guest = User.objects.get(username="Zara")
        self.assertFalse(guest.has_usable_password())
        self.assertTrue(group.members.filter(id=guest.id).exists())

        # Can immediately split an expense with the newly added guest
        exp_resp = self.client.post(
            reverse("web-expense-create", args=[group.id]),
            {
                "title": "Pizza",
                "amount": "30.00",
                "paid_by": self.alice.id,
                "split_type": "equal",
                "expense_date": "2026-12-10",
                "participants": [self.alice.id, guest.id],
            },
        )
        self.assertRedirects(exp_resp, reverse("web-group-detail", args=[group.id]))
        detail = self.client.get(reverse("web-group-detail", args=[group.id]))
        self.assertContains(detail, "Zara")
        self.assertContains(detail, "15.00 USD")

    def test_language_switcher_and_glass_auth_pages(self):
        # Login & signup pages include glassmorphic mirror card & Day/Night toggle
        login_resp = self.client.get(reverse("web-login"))
        self.assertEqual(login_resp.status_code, 200)
        self.assertContains(login_resp, "glass-card")
        self.assertContains(login_resp, "theme-toggle-btn")

        signup_resp = self.client.get(reverse("web-signup"))
        self.assertEqual(signup_resp.status_code, 200)
        self.assertContains(signup_resp, "glass-card")

        # Switch language to Nepali
        switch_ne = self.client.post(
            reverse("web-set-language"),
            {"lang": "ne", "next": reverse("web-login")},
        )
        self.assertRedirects(switch_ne, reverse("web-login"))
        ne_login = self.client.get(reverse("web-login"))
        self.assertContains(ne_login, "फेयरसेयर")
        self.assertContains(ne_login, "फेरि स्वागत छ")

        # Switch back to English
        self.client.post(
            reverse("web-set-language"),
            {"lang": "en", "next": reverse("web-login")},
        )
        en_login = self.client.get(reverse("web-login"))
        self.assertContains(en_login, "Welcome Back")
