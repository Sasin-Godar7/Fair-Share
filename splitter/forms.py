"""Django forms for the Expense Splitter web interface."""

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm

from .models import Expense, ExpenseGroup, Settlement

User = get_user_model()


class SignUpForm(UserCreationForm):
    """User registration form with optional email."""

    email = forms.EmailField(required=False)

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "email")


class ExpenseGroupForm(forms.ModelForm):
    """Form for creating a shared expense group."""

    class Meta:
        model = ExpenseGroup
        fields = ("name", "currency", "description")
        widgets = {
            "description": forms.Textarea(attrs={"rows": 2, "placeholder": "Optional notes..."}),
            "currency": forms.TextInput(attrs={"maxlength": 3, "placeholder": "USD"}),
        }

    def clean_currency(self):
        value = self.cleaned_data["currency"].strip().upper()
        if len(value) != 3 or not value.isalpha():
            raise forms.ValidationError("Enter a 3-letter ISO currency code (e.g. USD, EUR, PKR).")
        return value


class AddMemberForm(forms.Form):
    """Add an existing user or auto-create a guest member by name/username."""

    username = forms.CharField(
        max_length=150,
        widget=forms.TextInput(attrs={"placeholder": "Enter friend's name or username"}),
    )

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        if not username:
            raise forms.ValidationError("Please enter a name or username.")

        existing = User.objects.filter(username__iexact=username).first()
        if existing is not None:
            self.cleaned_data["user"] = existing
            self.cleaned_data["created_guest"] = False
            return existing.username

        guest_user = User.objects.create_user(username=username, password=None)
        self.cleaned_data["user"] = guest_user
        self.cleaned_data["created_guest"] = True
        return guest_user.username


class ExpenseForm(forms.ModelForm):
    """Form for logging an expense in a group."""

    class Meta:
        model = Expense
        fields = ("title", "amount", "paid_by", "split_type", "expense_date", "notes")
        widgets = {
            "expense_date": forms.DateInput(attrs={"type": "date"}),
            "notes": forms.Textarea(attrs={"rows": 2, "placeholder": "Optional receipt or details..."}),
        }

    def __init__(self, *args, group: ExpenseGroup, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["paid_by"].queryset = group.members.order_by("username")


class SettlementForm(forms.ModelForm):
    """Form for recording a repayment between two group members."""

    class Meta:
        model = Settlement
        fields = ("payer", "payee", "amount", "note")
        widgets = {
            "note": forms.TextInput(attrs={"placeholder": "e.g. Bank transfer, cash"}),
        }

    def __init__(self, *args, group: ExpenseGroup, **kwargs):
        super().__init__(*args, **kwargs)
        members = group.members.order_by("username")
        self.fields["payer"].queryset = members
        self.fields["payee"].queryset = members

    def clean(self):
        cleaned = super().clean()
        payer = cleaned.get("payer")
        payee = cleaned.get("payee")
        if payer and payee and payer == payee:
            raise forms.ValidationError("Payer and payee must be different people.")
        return cleaned
