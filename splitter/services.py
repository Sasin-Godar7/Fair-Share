"""Domain services for exact-cent expense splitting and debt simplification."""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal, ROUND_DOWN
from typing import Iterable

from django.contrib.auth import get_user_model

from .models import ExpenseGroup

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


def _to_cents(amount: Decimal) -> int:
    return int((amount * 100).to_integral_value())


def _from_cents(cents: int) -> Decimal:
    return (Decimal(cents) / Decimal(100)).quantize(CENT)


def calculate_equal_shares(
    total_amount: Decimal,
    user_ids: Iterable[int],
) -> dict[int, Decimal]:
    """Split ``total_amount`` equally across ``user_ids``, distributing remainder cents."""
    ordered_ids = list(user_ids)
    if not ordered_ids:
        raise ValueError("At least one participant is required.")
    if total_amount <= ZERO:
        raise ValueError("Total amount must be positive.")

    total_cents = _to_cents(total_amount)
    base_cents, remainder = divmod(total_cents, len(ordered_ids))
    return {
        uid: _from_cents(base_cents + (1 if idx < remainder else 0))
        for idx, uid in enumerate(ordered_ids)
    }


def calculate_percentage_shares(
    total_amount: Decimal,
    percentages: dict[int, Decimal],
) -> dict[int, Decimal]:
    """Split ``total_amount`` by percentage using largest-remainder cent allocation."""
    if not percentages:
        raise ValueError("At least one participant percentage is required.")
    if total_amount <= ZERO:
        raise ValueError("Total amount must be positive.")

    total_pct = sum(percentages.values(), ZERO).quantize(CENT)
    if total_pct != Decimal("100.00"):
        raise ValueError("Percentages must sum to exactly 100.00.")

    total_cents = _to_cents(total_amount)
    exact_cents: dict[int, Decimal] = {}
    floored_cents: dict[int, int] = {}

    for uid, pct in percentages.items():
        if pct < ZERO:
            raise ValueError("Percentages cannot be negative.")
        raw = (Decimal(total_cents) * pct) / Decimal(100)
        exact_cents[uid] = raw
        floored_cents[uid] = int(raw.to_integral_value(rounding=ROUND_DOWN))

    remainder = total_cents - sum(floored_cents.values())
    if remainder > 0:
        ranked = sorted(
            percentages.keys(),
            key=lambda uid: (exact_cents[uid] - floored_cents[uid], -uid),
            reverse=True,
        )
        for uid in ranked[:remainder]:
            floored_cents[uid] += 1

    return {uid: _from_cents(cents) for uid, cents in floored_cents.items()}


def simplify_debts(net_balances: dict[int, Decimal]) -> list[dict]:
    """Compute a minimal-transfer settlement plan from member net balances.

    Positive balances represent creditors (owed money); negative balances
    represent debtors (owe money). Uses greedy matching between largest
    debtor and largest creditor.
    """
    creditors = [
        [uid, _to_cents(amount)]
        for uid, amount in net_balances.items()
        if _to_cents(amount) > 0
    ]
    debtors = [
        [uid, -_to_cents(amount)]
        for uid, amount in net_balances.items()
        if _to_cents(amount) < 0
    ]

    creditors.sort(key=lambda item: (-item[1], item[0]))
    debtors.sort(key=lambda item: (-item[1], item[0]))

    transfers: list[dict] = []
    c_idx = 0
    d_idx = 0

    while c_idx < len(creditors) and d_idx < len(debtors):
        creditor_id, credit_cents = creditors[c_idx]
        debtor_id, debt_cents = debtors[d_idx]
        transfer_cents = min(credit_cents, debt_cents)

        transfers.append(
            {
                "from_user_id": debtor_id,
                "to_user_id": creditor_id,
                "amount": _from_cents(transfer_cents),
            }
        )

        creditors[c_idx][1] -= transfer_cents
        debtors[d_idx][1] -= transfer_cents

        if creditors[c_idx][1] == 0:
            c_idx += 1
        if debtors[d_idx][1] == 0:
            d_idx += 1

    return transfers


def compute_group_balances(group: ExpenseGroup) -> dict:
    """Return member-by-member totals and simplified settlement transfers."""
    User = get_user_model()
    member_users = {u.id: u for u in group.members.all()}

    paid: dict[int, Decimal] = defaultdict(lambda: ZERO)
    owed: dict[int, Decimal] = defaultdict(lambda: ZERO)
    settled_paid: dict[int, Decimal] = defaultdict(lambda: ZERO)
    settled_received: dict[int, Decimal] = defaultdict(lambda: ZERO)

    involved_ids = set(member_users.keys())

    expenses = group.expenses.prefetch_related("shares").all()
    for expense in expenses:
        paid[expense.paid_by_id] += expense.amount
        involved_ids.add(expense.paid_by_id)
        for share in expense.shares.all():
            owed[share.user_id] += share.amount_owed
            involved_ids.add(share.user_id)

    for settlement in group.settlements.all():
        settled_paid[settlement.payer_id] += settlement.amount
        settled_received[settlement.payee_id] += settlement.amount
        involved_ids.add(settlement.payer_id)
        involved_ids.add(settlement.payee_id)

    missing_ids = involved_ids - set(member_users.keys())
    if missing_ids:
        for user in User.objects.filter(id__in=missing_ids):
            member_users[user.id] = user

    net_balances: dict[int, Decimal] = {}
    member_summaries = []
    for uid in sorted(involved_ids):
        net = (
            paid[uid] - owed[uid] + settled_paid[uid] - settled_received[uid]
        ).quantize(CENT)
        net_balances[uid] = net
        user = member_users[uid]
        member_summaries.append(
            {
                "user_id": uid,
                "username": user.username,
                "total_paid": paid[uid].quantize(CENT),
                "total_owed": owed[uid].quantize(CENT),
                "net_balance": net,
            }
        )

    raw_transfers = simplify_debts(net_balances)
    simplified_transfers = [
        {
            "from_user_id": t["from_user_id"],
            "from_username": member_users[t["from_user_id"]].username,
            "to_user_id": t["to_user_id"],
            "to_username": member_users[t["to_user_id"]].username,
            "amount": t["amount"],
        }
        for t in raw_transfers
    ]

    total_spent = sum((e.amount for e in expenses), ZERO).quantize(CENT)
    return {
        "group_id": group.id,
        "group_name": group.name,
        "currency": group.currency,
        "total_spent": total_spent,
        "members": member_summaries,
        "simplified_settlements": simplified_transfers,
    }
