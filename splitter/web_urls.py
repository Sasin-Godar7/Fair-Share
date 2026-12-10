"""URL routes for the server-rendered Expense Splitter website."""

from django.contrib.auth import views as auth_views
from django.urls import path

from . import web_views

urlpatterns = [
    path("", web_views.home_view, name="web-home"),
    path("language/", web_views.set_language_view, name="web-set-language"),
    path("signup/", web_views.signup_view, name="web-signup"),
    path(
        "login/",
        auth_views.LoginView.as_view(
            template_name="splitter/login.html",
            redirect_authenticated_user=True,
        ),
        name="web-login",
    ),
    path("logout/", auth_views.LogoutView.as_view(), name="web-logout"),
    path("groups/new/", web_views.group_create_view, name="web-group-create"),
    path("history/", web_views.history_view, name="web-history"),
    path("groups/<int:group_id>/", web_views.group_detail_view, name="web-group-detail"),
    path("groups/<int:group_id>/history/", web_views.group_history_view, name="web-group-history"),
    path(
        "groups/<int:group_id>/members/add/",
        web_views.group_add_member_view,
        name="web-group-add-member",
    ),
    path(
        "groups/<int:group_id>/members/<int:user_id>/remove/",
        web_views.group_remove_member_view,
        name="web-group-remove-member",
    ),
    path(
        "groups/<int:group_id>/expenses/new/",
        web_views.expense_create_view,
        name="web-expense-create",
    ),
    path(
        "groups/<int:group_id>/expenses/<int:expense_id>/delete/",
        web_views.expense_delete_view,
        name="web-expense-delete",
    ),
    path(
        "groups/<int:group_id>/settlements/new/",
        web_views.settlement_create_view,
        name="web-settlement-create",
    ),
    path(
        "groups/<int:group_id>/settlements/<int:settlement_id>/delete/",
        web_views.settlement_delete_view,
        name="web-settlement-delete",
    ),
]
