from django.urls import path
from django.views.generic import RedirectView

from . import views

urlpatterns = [
    path("", RedirectView.as_view(pattern_name="match_generator", permanent=False), name="home"),
    path("favicon.ico", RedirectView.as_view(url="/static/img/logo.svg", permanent=False)),
    path("match-generator", views.match_generator_view, name="match_generator"),
    path("match-generator/", RedirectView.as_view(pattern_name="match_generator", permanent=False)),
    path("match-of-the-week", views.match_of_the_week_view, name="match_of_the_week"),
    path("teams", views.teams_list_view, name="teams_list"),
    path("teams/<slug:slug>", views.team_detail_view, name="team_detail"),
    path("match-history", views.match_history_view, name="match_history"),
    path("terms", views.legal_view, {"page": "terms"}, name="terms"),
    path("privacy-policy", views.legal_view, {"page": "privacy"}, name="privacy_policy"),
    path("cookies", views.legal_view, {"page": "cookies"}, name="cookies"),
    # JSON API endpoints
    path("api/filters/", views.api_filters_view, name="api_filters"),
    path("api/generate/", views.api_generate_view, name="api_generate"),
    path("api/preferences/", views.api_preferences_view, name="api_preferences"),
    path("api/history/delete-match/<int:match_id>/", views.api_delete_match_view, name="api_delete_match"),
    path("api/history/reset/", views.api_reset_history_and_exclusions_view, name="api_reset_history_and_exclusions"),
    path("api/history/clear/", views.api_clear_history_view, name="api_clear_history"),
    path("api/exclusions/reset/", views.api_reset_exclusions_view, name="api_reset_exclusions"),
]
