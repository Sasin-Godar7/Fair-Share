"""Server-rendered web views for the Expense Splitter website."""

from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .forms import (
    AddMemberForm,
    ExpenseForm,
    ExpenseGroupForm,
    SettlementForm,
    SignUpForm,
)
from .models import Expense, ExpenseGroup, ExpenseShare, Settlement
from .services import (
    calculate_equal_shares,
    calculate_percentage_shares,
    compute_group_balances,
)


def _get_member_group_or_404(user, group_id: int) -> ExpenseGroup:
    return get_object_or_404(
        ExpenseGroup.objects.prefetch_related("members"),
        id=group_id,
        members=user,
    )


@require_POST
def set_language_view(request):
    """Switch active UI language between English ('en') and Nepali ('ne')."""
    chosen = request.POST.get("lang", "en")
    request.session["ui_lang"] = "ne" if chosen == "ne" else "en"
    next_url = request.POST.get("next") or request.META.get("HTTP_REFERER") or "/"
    if not url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
        next_url = "/"
    return redirect(next_url)


def home_view(request):
    """Render landing page for guests or the group dashboard for signed-in users."""
    if not request.user.is_authenticated:
        return render(request, "splitter/home.html")

    groups = (
        ExpenseGroup.objects.filter(members=request.user)
        .select_related("created_by")
        .prefetch_related("members")
        .distinct()
    )

    group_cards = []
    overall_net = Decimal("0.00")
    for group in groups:
        summary = compute_group_balances(group)
        user_net = Decimal("0.00")
        for member in summary["members"]:
            if member["user_id"] == request.user.id:
                user_net = member["net_balance"]
                break
        overall_net += user_net
        group_cards.append(
            {
                "group": group,
                "total_spent": summary["total_spent"],
                "user_net": user_net,
                "member_count": group.members.count(),
            }
        )

    return render(
        request,
        "splitter/home.html",
        {
            "group_cards": group_cards,
            "overall_net": overall_net,
            "group_count": len(group_cards),
        },
    )


def signup_view(request):
    """Register a new user account and sign them in immediately."""
    if request.user.is_authenticated:
        return redirect("web-home")

    if request.method == "POST":
        form = SignUpForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, f"Welcome, {user.username}! Your account is ready.")
            return redirect("web-home")
    else:
        form = SignUpForm()

    return render(request, "splitter/signup.html", {"form": form})


@login_required
def group_create_view(request):
    """Create a new shared expense group."""
    if request.method == "POST":
        form = ExpenseGroupForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                group = form.save(commit=False)
                group.created_by = request.user
                group.save()
                group.members.add(request.user)
            messages.success(request, f"Created group '{group.name}'.")
            return redirect("web-group-detail", group_id=group.id)
    else:
        form = ExpenseGroupForm()

    return render(request, "splitter/group_form.html", {"form": form})


@login_required
def group_detail_view(request, group_id: int):
    """Display group overview, balances, simplified settlements, and member tools."""
    group = _get_member_group_or_404(request.user, group_id)
    balances = compute_group_balances(group)
    user_net = Decimal("0.00")
    for member in balances["members"]:
        if member["user_id"] == request.user.id:
            user_net = member["net_balance"]
            break

    member_form = AddMemberForm()
    settlement_form = SettlementForm(
        group=group,
        initial={"payer": request.user},
    )

    return render(
        request,
        "splitter/group_detail.html",
        {
            "group": group,
            "balances": balances,
            "user_net": user_net,
            "expense_count": group.expenses.count(),
            "settlement_count": group.settlements.count(),
            "member_form": member_form,
            "settlement_form": settlement_form,
        },
    )


@login_required
def group_history_view(request, group_id: int):
    """Dedicated page showing full expense and repayment history for one group."""
    group = _get_member_group_or_404(request.user, group_id)
    expenses = (
        group.expenses.select_related("paid_by", "group")
        .prefetch_related("shares__user")
        .all()
    )
    settlements = group.settlements.select_related("payer", "payee", "group").all()

    return render(
        request,
        "splitter/history.html",
        {
            "group": group,
            "expenses": expenses,
            "settlements": settlements,
            "is_group_scoped": True,
        },
    )


@login_required
def history_view(request):
    """Dedicated page showing expense and repayment history across user's groups."""
    user_groups = ExpenseGroup.objects.filter(members=request.user).order_by("name").distinct()
    selected_group_id = request.GET.get("group")
    selected_group = None

    if selected_group_id and selected_group_id.isdigit():
        selected_group = user_groups.filter(id=int(selected_group_id)).first()

    target_groups = [selected_group] if selected_group else list(user_groups)
    expenses = (
        Expense.objects.filter(group__in=target_groups)
        .select_related("paid_by", "group")
        .prefetch_related("shares__user")
        .all()
    )
    settlements = (
        Settlement.objects.filter(group__in=target_groups)
        .select_related("payer", "payee", "group")
        .all()
    )

    return render(
        request,
        "splitter/history.html",
        {
            "groups": user_groups,
            "selected_group": selected_group,
            "expenses": expenses,
            "settlements": settlements,
            "is_group_scoped": False,
        },
    )


@login_required
@require_POST
def group_add_member_view(request, group_id: int):
    """Add an existing user to the group."""
    group = _get_member_group_or_404(request.user, group_id)
    form = AddMemberForm(request.POST)
    if form.is_valid():
        user_to_add = form.cleaned_data["user"]
        created_guest = form.cleaned_data.get("created_guest", False)
        if group.members.filter(id=user_to_add.id).exists():
            messages.info(request, f"{user_to_add.username} is already in this group.")
        else:
            group.members.add(user_to_add)
            if created_guest:
                messages.success(
                    request,
                    f"Added '{user_to_add.username}' as a new member in {group.name}.",
                )
            else:
                messages.success(request, f"Added {user_to_add.username} to {group.name}.")
    else:
        for error_list in form.errors.values():
            for err in error_list:
                messages.error(request, err)
    return redirect("web-group-detail", group_id=group.id)


@login_required
@require_POST
def group_remove_member_view(request, group_id: int, user_id: int):
    """Remove a member if they are not the creator and have a zero balance."""
    group = _get_member_group_or_404(request.user, group_id)
    if user_id == group.created_by_id:
        messages.error(request, "The group creator cannot be removed.")
        return redirect("web-group-detail", group_id=group.id)

    balances = compute_group_balances(group)
    for member in balances["members"]:
        if member["user_id"] == user_id and member["net_balance"] != Decimal("0.00"):
            messages.error(
                request,
                f"Cannot remove {member['username']} while their balance is non-zero.",
            )
            return redirect("web-group-detail", group_id=group.id)

    group.members.remove(user_id)
    messages.success(request, "Member removed from group.")
    return redirect("web-group-detail", group_id=group.id)


@login_required
def expense_create_view(request, group_id: int):
    """Create a new group expense with equal, exact, or percentage splitting."""
    group = _get_member_group_or_404(request.user, group_id)
    members = list(group.members.order_by("username"))

    if request.method == "POST":
        form = ExpenseForm(request.POST, group=group)
        split_error = None
        computed_shares = None

        if form.is_valid():
            amount = form.cleaned_data["amount"]
            split_type = form.cleaned_data["split_type"]

            try:
                if split_type == Expense.SplitType.EQUAL:
                    selected_ids = [
                        int(uid)
                        for uid in request.POST.getlist("participants")
                        if uid.isdigit()
                    ]
                    member_id_set = {m.id for m in members}
                    selected_ids = [uid for uid in selected_ids if uid in member_id_set]
                    if not selected_ids:
                        raise ValueError("Select at least one participant for an equal split.")
                    computed_shares = calculate_equal_shares(amount, selected_ids)

                elif split_type == Expense.SplitType.EXACT:
                    exact_shares = {}
                    for m in members:
                        raw = (request.POST.get(f"exact_{m.id}") or "0").strip()
                        try:
                            val = Decimal(raw).quantize(Decimal("0.01"))
                        except InvalidOperation:
                            raise ValueError(f"Invalid exact amount for {m.username}.")
                        if val < Decimal("0.00"):
                            raise ValueError("Exact amounts cannot be negative.")
                        if val > Decimal("0.00"):
                            exact_shares[m.id] = val
                    if sum(exact_shares.values(), Decimal("0.00")) != amount:
                        raise ValueError(
                            f"Exact amounts must add up to {amount} {group.currency}."
                        )
                    computed_shares = exact_shares

                elif split_type == Expense.SplitType.PERCENTAGE:
                    pct_shares = {}
                    for m in members:
                        raw = (request.POST.get(f"pct_{m.id}") or "0").strip()
                        try:
                            val = Decimal(raw).quantize(Decimal("0.01"))
                        except InvalidOperation:
                            raise ValueError(f"Invalid percentage for {m.username}.")
                        if val < Decimal("0.00"):
                            raise ValueError("Percentages cannot be negative.")
                        if val > Decimal("0.00"):
                            pct_shares[m.id] = val
                    computed_shares = calculate_percentage_shares(amount, pct_shares)

            except ValueError as exc:
                split_error = str(exc)

            if split_error is None and computed_shares is not None:
                with transaction.atomic():
                    expense = form.save(commit=False)
                    expense.group = group
                    expense.save()
                    ExpenseShare.objects.bulk_create(
                        [
                            ExpenseShare(
                                expense=expense,
                                user_id=uid,
                                amount_owed=share_amt,
                            )
                            for uid, share_amt in computed_shares.items()
                        ]
                    )
                messages.success(request, f"Added expense '{expense.title}'.")
                return redirect("web-group-detail", group_id=group.id)
    else:
        form = ExpenseForm(group=group, initial={"paid_by": request.user})
        split_error = None

    return render(
        request,
        "splitter/expense_form.html",
        {
            "group": group,
            "members": members,
            "form": form,
            "split_error": split_error,
        },
    )


@login_required
@require_POST
def expense_delete_view(request, group_id: int, expense_id: int):
    """Delete an expense from a group."""
    group = _get_member_group_or_404(request.user, group_id)
    expense = get_object_or_404(Expense, id=expense_id, group=group)
    title = expense.title
    expense.delete()
    messages.success(request, f"Deleted expense '{title}'.")
    next_url = request.POST.get("next")
    if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
        return redirect(next_url)
    return redirect("web-group-history", group_id=group.id)


@login_required
@require_POST
def settlement_create_view(request, group_id: int):
    """Record a repayment between two members of a group."""
    group = _get_member_group_or_404(request.user, group_id)
    form = SettlementForm(request.POST, group=group)
    if form.is_valid():
        settlement = form.save(commit=False)
        settlement.group = group
        settlement.created_by = request.user
        settlement.save()
        messages.success(
            request,
            f"Recorded settlement: {settlement.payer.username} paid "
            f"{settlement.payee.username} {settlement.amount} {group.currency}.",
        )
    else:
        for error_list in form.errors.values():
            for err in error_list:
                messages.error(request, err)
    return redirect("web-group-detail", group_id=group.id)


@login_required
@require_POST
def settlement_delete_view(request, group_id: int, settlement_id: int):
    """Delete a recorded settlement."""
    group = _get_member_group_or_404(request.user, group_id)
    settlement = get_object_or_404(Settlement, id=settlement_id, group=group)
    settlement.delete()
    messages.success(request, "Settlement removed.")
    next_url = request.POST.get("next")
    if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
        return redirect(next_url)
    return redirect("web-group-history", group_id=group.id)
