from typing import Dict, List

from django.db import transaction

from generator.models import (
    ExcludedPairing,
    ExcludedTeam,
    GeneratedMatch,
    GenerationBatch,
    Team,
    UserPreferences,
)


def get_history_summary(preferences: UserPreferences, current_session_id: str) -> Dict[str, object]:
    matches_qs = GeneratedMatch.objects.filter(batch__preferences=preferences)
    total_matches = matches_qs.count()
    current_session_matches = matches_qs.filter(batch__browser_session_id=current_session_id).count()
    previous_session_matches = total_matches - current_session_matches

    excluded_qs = ExcludedPairing.objects.filter(preferences=preferences)
    excluded_total = excluded_qs.count()
    excluded_current = excluded_qs.filter(browser_session_id=current_session_id).count()
    excluded_previous = excluded_total - excluded_current
    excluded_teams_count = ExcludedTeam.objects.filter(preferences=preferences).count()

    return {
        "total_matches": total_matches,
        "current_session_matches": current_session_matches,
        "previous_session_matches": previous_session_matches,
        "excluded_pairings_count": excluded_total,
        "excluded_teams_count": excluded_teams_count,
        "excluded_current_session_count": excluded_current,
        "excluded_previous_session_count": excluded_previous,
        "exclude_previous_matches": preferences.exclude_previous_matches,
        "exclude_played_teams": preferences.exclude_played_teams,
    }


def get_history_batches(
    preferences: UserPreferences,
    current_session_id: str,
    session_scope: str = "all",
    category_filter: str = "all",
) -> List[dict]:
    """Return unlimited batch-grouped history ordered newest first (no artificial cap)."""
    batches_qs = (
        GenerationBatch.objects.filter(preferences=preferences)
        .prefetch_related("matches__home_team", "matches__away_team")
        .order_by("-created_at")
    )

    if session_scope == "current":
        batches_qs = batches_qs.filter(browser_session_id=current_session_id)
    elif session_scope == "previous":
        batches_qs = batches_qs.exclude(browser_session_id=current_session_id)

    result = []
    for batch in batches_qs:
        matches = list(batch.matches.all())
        if category_filter in {Team.CATEGORY_CLUB, Team.CATEGORY_COUNTRY}:
            matches = [
                m
                for m in matches
                if (m.home_team_category or (m.home_team.category if m.home_team else ""))
                == category_filter
            ]
        if not matches:
            continue

        is_current = batch.browser_session_id == current_session_id
        result.append(
            {
                "batch": batch,
                "short_code": batch.short_code,
                "is_current_session": is_current,
                "session_label": "Current Session" if is_current else "Previous Session",
                "matches": matches,
            }
        )
    return result


@transaction.atomic
def delete_match_record(preferences: UserPreferences, match_id: int) -> bool:
    match = (
        GeneratedMatch.objects.select_related("batch")
        .filter(id=match_id, batch__preferences=preferences)
        .first()
    )
    if match is None:
        return False
    batch = match.batch
    match.delete()
    remaining = batch.matches.count()
    if remaining == 0:
        batch.delete()
    else:
        batch.generated_count = remaining
        batch.save(update_fields=["generated_count"])
    return True


@transaction.atomic
def clear_match_history(preferences: UserPreferences) -> int:
    """Delete all generated matches and batches for this user without modifying exclusions or preferences."""
    match_count = GeneratedMatch.objects.filter(batch__preferences=preferences).count()
    GenerationBatch.objects.filter(preferences=preferences).delete()
    return match_count


@transaction.atomic
def reset_exclusion_list(preferences: UserPreferences, scope: str = "all") -> int:
    """Reset pairing and/or team exclusions independently of match history and toggle preferences."""
    deleted_total = 0
    if scope in {"all", "pairings"}:
        deleted_pairings, _ = ExcludedPairing.objects.filter(preferences=preferences).delete()
        deleted_total += deleted_pairings
    if scope in {"all", "teams"}:
        deleted_teams, _ = ExcludedTeam.objects.filter(preferences=preferences).delete()
        deleted_total += deleted_teams
    return deleted_total


@transaction.atomic
def reset_history_and_exclusions(preferences: UserPreferences) -> Dict[str, int]:
    """Clear all match history and reset active pairing/team exclusions together while preserving preferences."""
    deleted_matches = clear_match_history(preferences)
    deleted_exclusions = reset_exclusion_list(preferences, scope="all")
    return {
        "deleted_matches": deleted_matches,
        "deleted_exclusions": deleted_exclusions,
        "deleted_count": deleted_matches + deleted_exclusions,
    }
