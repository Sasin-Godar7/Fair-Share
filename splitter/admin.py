from django.contrib import admin

from .models import Expense, ExpenseGroup, ExpenseShare, Settlement


class ExpenseShareInline(admin.TabularInline):
    model = ExpenseShare
    extra = 0


@admin.register(ExpenseGroup)
class ExpenseGroupAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "currency", "created_by", "created_at")
    search_fields = ("name", "created_by__username")
    filter_horizontal = ("members",)


@admin.register(Expense)
class ExpenseAdmin(admin.ModelAdmin):
    list_display = ("id", "title", "group", "amount", "paid_by", "split_type", "expense_date")
    list_filter = ("split_type", "group")
    search_fields = ("title", "paid_by__username")
    inlines = [ExpenseShareInline]


@admin.register(Settlement)
class SettlementAdmin(admin.ModelAdmin):
    list_display = ("id", "group", "payer", "payee", "amount", "settled_at")
    list_filter = ("group",)
