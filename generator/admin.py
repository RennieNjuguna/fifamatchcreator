from django.contrib import admin

from .models import (
    ExcludedPairing,
    ExcludedTeam,
    Fixture,
    GeneratedMatch,
    GenerationBatch,
    League,
    LeagueParticipant,
    LeagueRound,
    Team,
    UserPreferences,
    WeeklyFeaturedMatch,
)


@admin.register(Team)
class TeamAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "category",
        "gender",
        "country",
        "division",
        "overall_rating",
        "strength",
        "is_active",
    )
    list_filter = ("category", "gender", "country", "division", "strength", "is_active")
    search_fields = ("name", "slug", "country", "division")


@admin.register(UserPreferences)
class UserPreferencesAdmin(admin.ModelAdmin):
    list_display = (
        "visitor_id",
        "exclude_previous_matches",
        "exclude_played_teams",
        "preferred_gender",
        "preferred_team_type",
        "updated_at",
    )


@admin.register(GenerationBatch)
class GenerationBatchAdmin(admin.ModelAdmin):
    list_display = (
        "short_code",
        "preferences",
        "browser_session_id",
        "requested_count",
        "generated_count",
        "team_type_filter",
        "gender_filter",
        "exclude_enabled",
        "exclude_teams_enabled",
        "created_at",
    )
    list_filter = ("team_type_filter", "gender_filter", "exclude_enabled", "exclude_teams_enabled")


@admin.register(GeneratedMatch)
class GeneratedMatchAdmin(admin.ModelAdmin):
    list_display = (
        "home_team_name",
        "away_team_name",
        "batch",
        "pair_key",
        "status",
        "created_at",
    )
    list_filter = ("status",)


@admin.register(ExcludedPairing)
class ExcludedPairingAdmin(admin.ModelAdmin):
    list_display = ("preferences", "team_low", "team_high", "browser_session_id", "created_at")


@admin.register(ExcludedTeam)
class ExcludedTeamAdmin(admin.ModelAdmin):
    list_display = ("preferences", "team", "browser_session_id", "created_at")


@admin.register(WeeklyFeaturedMatch)
class WeeklyFeaturedMatchAdmin(admin.ModelAdmin):
    list_display = ("week_key", "home_team", "away_team", "created_at")


@admin.register(League)
class LeagueAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "format",
        "number_of_teams",
        "gender",
        "team_type",
        "status",
        "teams_confirmed",
        "fixtures_generated",
        "created_at",
    )
    list_filter = ("format", "gender", "team_type", "status", "teams_confirmed", "fixtures_generated")
    search_fields = ("name",)


@admin.register(LeagueParticipant)
class LeagueParticipantAdmin(admin.ModelAdmin):
    list_display = ("league", "team", "is_locked", "seed_order", "created_at")
    list_filter = ("is_locked",)
    search_fields = ("league__name", "team__name")


@admin.register(LeagueRound)
class LeagueRoundAdmin(admin.ModelAdmin):
    list_display = ("league", "round_number", "leg", "bye_team")


@admin.register(Fixture)
class FixtureAdmin(admin.ModelAdmin):
    list_display = (
        "league",
        "round_number",
        "home_team",
        "away_team",
        "home_score",
        "away_score",
        "status",
        "match_date",
    )
    list_filter = ("status", "leg")
    search_fields = ("league__name", "home_team__name", "away_team__name")
