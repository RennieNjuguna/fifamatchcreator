import random
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Dict, List, Optional, Sequence, Tuple

from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime

from generator.models import (
    Fixture,
    League,
    LeagueParticipant,
    LeagueRound,
    Team,
    UserPreferences,
)
from generator.services.match_generator import (
    _parse_bool,
    filter_eligible_teams,
    parse_strength_strict,
)


class LeagueServiceError(Exception):
    """Domain validation or state error raised by League Management services."""


@dataclass
class LeagueConfigInput:
    name: str
    number_of_teams: int
    format: str
    gender: str
    team_type: str
    min_strength: Decimal
    max_strength: Decimal
    country_filter: str = ""
    division_filter: str = ""
    win_points: int = 3
    draw_points: int = 1
    loss_points: int = 0
    tie_breaker: str = League.TIE_BREAKER_H2H
    is_public: bool = True


def can_manage_league(request, ctx, league: League) -> bool:
    """Authorize creator (cookie profile or authenticated user) and Django staff."""
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        if user.is_staff or user.is_superuser:
            return True
        if league.owner_user_id and league.owner_user_id == user.id:
            return True
    if league.owner_id and ctx is not None and league.owner_id == ctx.preferences.id:
        return True
    return False


def _parse_int_bounded(raw_val, field_label: str, min_val: int, max_val: int, default: Optional[int] = None) -> int:
    if raw_val in (None, "") and default is not None:
        return default
    try:
        val = int(raw_val)
    except (TypeError, ValueError):
        raise LeagueServiceError(f"{field_label} must be a valid whole number.")
    if val < min_val or val > max_val:
        raise LeagueServiceError(f"{field_label} must be between {min_val} and {max_val}.")
    return val


def parse_league_config(raw: dict) -> LeagueConfigInput:
    """Validate and normalize Stage 1 league configuration payload."""
    name = str(raw.get("name", "") or "").strip()
    if not name:
        raise LeagueServiceError("League name is required.")
    if len(name) > 120:
        raise LeagueServiceError("League name must be 120 characters or fewer.")

    number_of_teams = _parse_int_bounded(
        raw.get("number_of_teams"), "Number of teams", 2, 40, default=6
    )

    fmt = str(raw.get("format", League.FORMAT_SINGLE) or "").strip().lower()
    if fmt not in {League.FORMAT_SINGLE, League.FORMAT_DOUBLE}:
        raise LeagueServiceError("League format must be Single Round Robin or Double Round Robin.")

    gender = str(raw.get("gender", UserPreferences.GENDER_FILTER_MEN) or "").strip().lower()
    if gender not in {
        UserPreferences.GENDER_FILTER_MEN,
        UserPreferences.GENDER_FILTER_WOMEN,
        UserPreferences.GENDER_FILTER_MIXED,
    }:
        raise LeagueServiceError("Gender must be Men, Women, or Mixed.")

    team_type = str(raw.get("team_type", Team.CATEGORY_CLUB) or "").strip().lower()
    if team_type not in {Team.CATEGORY_CLUB, Team.CATEGORY_COUNTRY}:
        raise LeagueServiceError("Team Type must be Club or Country.")

    min_strength = parse_strength_strict(raw.get("min_strength", "0.5"))
    max_strength = parse_strength_strict(raw.get("max_strength", "5.0"))
    if min_strength is None or max_strength is None:
        raise LeagueServiceError("Star ratings must be valid 0.5 increments between 0.5 and 5.0.")
    if min_strength > max_strength:
        raise LeagueServiceError("Minimum star rating cannot exceed maximum star rating.")

    country_filter = str(raw.get("country", raw.get("country_filter", "")) or "").strip()
    division_filter = str(raw.get("division", raw.get("division_filter", "")) or "").strip()
    if not country_filter:
        division_filter = ""

    win_points = _parse_int_bounded(raw.get("win_points"), "Win points", 0, 10, default=3)
    draw_points = _parse_int_bounded(raw.get("draw_points"), "Draw points", 0, 10, default=1)
    loss_points = _parse_int_bounded(raw.get("loss_points"), "Loss points", 0, 10, default=0)

    tie_breaker = str(raw.get("tie_breaker", League.TIE_BREAKER_H2H) or "").strip().lower()
    valid_tie_breakers = {choice[0] for choice in League.TIE_BREAKER_CHOICES}
    if tie_breaker not in valid_tie_breakers:
        tie_breaker = League.TIE_BREAKER_H2H

    is_public = _parse_bool(raw.get("is_public"), True)

    return LeagueConfigInput(
        name=name,
        number_of_teams=number_of_teams,
        format=fmt,
        gender=gender,
        team_type=team_type,
        min_strength=min_strength,
        max_strength=max_strength,
        country_filter=country_filter,
        division_filter=division_filter,
        win_points=win_points,
        draw_points=draw_points,
        loss_points=loss_points,
        tie_breaker=tie_breaker,
        is_public=is_public,
    )


def get_eligible_teams_for_league(
    league: League,
    search_query: str = "",
    ignore_optional_filters: bool = False,
    country_override: Optional[str] = None,
    division_override: Optional[str] = None,
    min_strength_override: Optional[Decimal] = None,
    max_strength_override: Optional[Decimal] = None,
) -> List[Team]:
    """
    Reuse the shared Team filtering engine for league team selection.
    Always enforces the league's team_type (Club/Country) and gender filter.
    """
    if ignore_optional_filters:
        country = country_override if country_override is not None else ""
        division = division_override if division_override is not None else ""
        min_s = min_strength_override if min_strength_override is not None else Decimal("0.5")
        max_s = max_strength_override if max_strength_override is not None else Decimal("5.0")
    else:
        country = country_override if country_override is not None else league.country_filter
        division = division_override if division_override is not None else league.division_filter
        min_s = min_strength_override if min_strength_override is not None else league.min_strength
        max_s = max_strength_override if max_strength_override is not None else league.max_strength

    return filter_eligible_teams(
        gender=league.gender,
        team_type=league.team_type,
        min_strength=min_s,
        max_strength=max_s,
        country=country,
        division=division if country else "",
        search_query=search_query,
    )


@transaction.atomic
def create_league(
    config: LeagueConfigInput,
    owner: Optional[UserPreferences] = None,
    owner_user=None,
) -> League:
    """Create a new League in draft status using validated configuration."""
    league = League.objects.create(
        owner=owner,
        owner_user=owner_user,
        name=config.name,
        format=config.format,
        number_of_teams=config.number_of_teams,
        gender=config.gender,
        team_type=config.team_type,
        min_strength=config.min_strength,
        max_strength=config.max_strength,
        country_filter=config.country_filter,
        division_filter=config.division_filter,
        win_points=config.win_points,
        draw_points=config.draw_points,
        loss_points=config.loss_points,
        tie_breaker=config.tie_breaker,
        is_public=config.is_public,
        status=League.STATUS_DRAFT,
    )
    return league


@transaction.atomic
def update_league_config(league_id: int, config: LeagueConfigInput) -> League:
    """Update Stage 1 configuration for a league before fixtures are generated."""
    league = League.objects.select_for_update().get(pk=league_id)
    if league.is_locked_for_team_changes:
        raise LeagueServiceError(
            "League configuration cannot be changed after fixtures have been generated."
        )

    league.name = config.name
    league.format = config.format
    league.number_of_teams = config.number_of_teams
    league.gender = config.gender
    league.team_type = config.team_type
    league.min_strength = config.min_strength
    league.max_strength = config.max_strength
    league.country_filter = config.country_filter
    league.division_filter = config.division_filter
    league.win_points = config.win_points
    league.draw_points = config.draw_points
    league.loss_points = config.loss_points
    league.tie_breaker = config.tie_breaker
    league.is_public = config.is_public
    league.teams_confirmed = False
    league.status = League.STATUS_DRAFT
    league.save()

    # Remove any participants incompatible with updated team_type or gender
    participants = list(league.participants.select_related("team").order_by("seed_order", "id"))
    kept = []
    for p in participants:
        compatible_type = p.team.category == league.team_type
        compatible_gender = (
            league.gender == UserPreferences.GENDER_FILTER_MIXED
            or p.team.gender == league.gender
        )
        if compatible_type and compatible_gender and len(kept) < league.number_of_teams:
            kept.append(p)
        else:
            p.delete()

    for idx, p in enumerate(kept):
        if p.seed_order != idx:
            p.seed_order = idx
            p.save(update_fields=["seed_order"])

    return league


def _require_editable_participants(league: League):
    if league.is_locked_for_team_changes:
        raise LeagueServiceError(
            "Participating teams are permanently locked once fixtures have been generated."
        )
    if league.teams_confirmed:
        raise LeagueServiceError(
            "Participating teams are confirmed. Unlock team selection first to modify teams."
        )


def serialize_participants(league: League) -> List[dict]:
    participants = (
        league.participants.select_related("team")
        .order_by("seed_order", "id")
    )
    return [
        {
            "id": p.id,
            "team_id": p.team_id,
            "is_locked": p.is_locked,
            "seed_order": p.seed_order,
            "team": p.team.to_dict(),
        }
        for p in participants
    ]


@transaction.atomic
def select_random_teams_for_league(league_id: int) -> List[dict]:
    """
    Randomly select up to league.number_of_teams unique eligible teams,
    preserving any locked LeagueParticipants and never introducing duplicates.
    """
    league = League.objects.select_for_update().get(pk=league_id)
    _require_editable_participants(league)

    locked_participants = list(
        league.participants.select_related("team")
        .filter(is_locked=True)
        .order_by("seed_order", "id")
    )
    if len(locked_participants) > league.number_of_teams:
        locked_participants = locked_participants[: league.number_of_teams]

    locked_team_ids = {p.team_id for p in locked_participants}
    needed = league.number_of_teams - len(locked_participants)

    eligible = get_eligible_teams_for_league(league)
    available_pool = [t for t in eligible if t.id not in locked_team_ids]

    if len(available_pool) < needed:
        raise LeagueServiceError(
            f"Not enough eligible teams match the league filters: "
            f"need {needed} more team(s), but only {len(available_pool)} eligible team(s) remain."
        )

    chosen = random.sample(available_pool, needed) if needed > 0 else []

    # Preserve locked slot positions where possible, filling open slots cleanly
    locked_by_slot: Dict[int, LeagueParticipant] = {}
    overflow_locked: List[LeagueParticipant] = []
    for lp in locked_participants:
        if 0 <= lp.seed_order < league.number_of_teams and lp.seed_order not in locked_by_slot:
            locked_by_slot[lp.seed_order] = lp
        else:
            overflow_locked.append(lp)

    # Delete unlocked participants so we replace only unlocked slots
    league.participants.filter(is_locked=False).delete()
    if overflow_locked:
        for lp in overflow_locked:
            for slot in range(league.number_of_teams):
                if slot not in locked_by_slot:
                    lp.seed_order = slot
                    lp.save(update_fields=["seed_order"])
                    locked_by_slot[slot] = lp
                    break

    chosen_iter = iter(chosen)
    new_rows = []
    for slot in range(league.number_of_teams):
        if slot in locked_by_slot:
            continue
        team = next(chosen_iter)
        new_rows.append(
            LeagueParticipant(
                league=league,
                team=team,
                is_locked=False,
                seed_order=slot,
            )
        )

    for row in new_rows:
        row.save()

    return serialize_participants(league)


@transaction.atomic
def replace_participant_randomly(league_id: int, team_id: int) -> List[dict]:
    """Replace a single unlocked participant with another unique eligible random team."""
    league = League.objects.select_for_update().get(pk=league_id)
    _require_editable_participants(league)

    participant = (
        league.participants.select_related("team").filter(team_id=team_id).first()
    )
    if participant is None:
        raise LeagueServiceError("Selected team is not part of this league.")
    if participant.is_locked:
        raise LeagueServiceError(
            f"{participant.team.name} is locked. Unlock it before replacing."
        )

    current_ids = set(league.participants.values_list("team_id", flat=True))
    eligible = get_eligible_teams_for_league(league)
    candidates = [t for t in eligible if t.id not in current_ids]
    if not candidates:
        raise LeagueServiceError(
            "No alternative eligible teams match the league filters to replace this team."
        )

    replacement = random.choice(candidates)
    participant.team = replacement
    participant.save()
    return serialize_participants(league)


@transaction.atomic
def toggle_participant_lock(
    league_id: int, team_id: int, locked: Optional[bool] = None
) -> List[dict]:
    """Lock or unlock a participating team so randomization preserves it."""
    league = League.objects.select_for_update().get(pk=league_id)
    _require_editable_participants(league)

    participant = league.participants.filter(team_id=team_id).first()
    if participant is None:
        raise LeagueServiceError("Selected team is not part of this league.")

    participant.is_locked = (not participant.is_locked) if locked is None else bool(locked)
    participant.save(update_fields=["is_locked"])
    return serialize_participants(league)


@transaction.atomic
def add_manual_participant(league_id: int, team_id: int) -> List[dict]:
    """Manually add a team from the existing database to a draft league."""
    league = League.objects.select_for_update().get(pk=league_id)
    _require_editable_participants(league)

    if league.participants.filter(team_id=team_id).exists():
        raise LeagueServiceError("This team is already selected for the league.")

    current_count = league.participants.count()
    if current_count >= league.number_of_teams:
        raise LeagueServiceError(
            f"All {league.number_of_teams} team slots are already filled. Remove or replace a team first."
        )

    team = Team.objects.filter(pk=team_id, is_active=True).first()
    if team is None:
        raise LeagueServiceError("Selected team could not be found.")

    if team.category != league.team_type:
        raise LeagueServiceError(
            f"{team.name} is a {team.category_label} team and cannot join a {league.team_type_label} league."
        )
    if (
        league.gender in {Team.GENDER_MEN, Team.GENDER_WOMEN}
        and team.gender != league.gender
    ):
        raise LeagueServiceError(
            f"{team.name} ({team.gender_label}) does not match the league gender filter ({league.gender_label})."
        )

    used_slots = set(league.participants.values_list("seed_order", flat=True))
    next_slot = 0
    while next_slot in used_slots:
        next_slot += 1

    LeagueParticipant.objects.create(
        league=league,
        team=team,
        is_locked=False,
        seed_order=next_slot,
    )
    return serialize_participants(league)


@transaction.atomic
def remove_manual_participant(league_id: int, team_id: int) -> List[dict]:
    """Remove a team from a draft league before confirmation/fixture generation."""
    league = League.objects.select_for_update().get(pk=league_id)
    _require_editable_participants(league)

    participant = league.participants.filter(team_id=team_id).first()
    if participant is None:
        raise LeagueServiceError("Team is not in this league.")
    participant.delete()

    remaining = list(league.participants.order_by("seed_order", "id"))
    for idx, p in enumerate(remaining):
        if p.seed_order != idx:
            p.seed_order = idx
            p.save(update_fields=["seed_order"])

    return serialize_participants(league)


@transaction.atomic
def set_manual_teams_for_league(
    league_id: int, team_ids: Sequence[int], lock_all: bool = False
) -> List[dict]:
    """Replace the draft league roster with an explicit deduplicated list of team IDs."""
    league = League.objects.select_for_update().get(pk=league_id)
    _require_editable_participants(league)

    unique_ids: List[int] = []
    seen = set()
    for raw_id in team_ids:
        try:
            tid = int(raw_id)
        except (TypeError, ValueError):
            raise LeagueServiceError("Invalid team identifier supplied.")
        if tid in seen:
            raise LeagueServiceError("Duplicate teams are not allowed in a league.")
        seen.add(tid)
        unique_ids.append(tid)

    if len(unique_ids) > league.number_of_teams:
        raise LeagueServiceError(
            f"Cannot select more than {league.number_of_teams} teams."
        )

    teams_by_id = {
        t.id: t for t in Team.objects.filter(id__in=unique_ids, is_active=True)
    }
    if len(teams_by_id) != len(unique_ids):
        raise LeagueServiceError("One or more selected teams could not be found.")

    league.participants.all().delete()
    for idx, tid in enumerate(unique_ids):
        team = teams_by_id[tid]
        if team.category != league.team_type:
            raise LeagueServiceError(
                f"{team.name} is a {team.category_label} team and cannot join a {league.team_type_label} league."
            )
        if (
            league.gender in {Team.GENDER_MEN, Team.GENDER_WOMEN}
            and team.gender != league.gender
        ):
            raise LeagueServiceError(
                f"{team.name} ({team.gender_label}) does not match the league gender filter ({league.gender_label})."
            )
        LeagueParticipant.objects.create(
            league=league,
            team=team,
            is_locked=bool(lock_all),
            seed_order=idx,
        )

    return serialize_participants(league)


@transaction.atomic
def confirm_league_teams(league_id: int) -> League:
    """Confirm final participating teams prior to fixture generation."""
    league = League.objects.select_for_update().get(pk=league_id)
    if league.is_locked_for_team_changes:
        raise LeagueServiceError(
            "Fixtures have already been generated for this league."
        )

    participants = list(league.participants.select_related("team"))
    if len(participants) != league.number_of_teams:
        raise LeagueServiceError(
            f"Please select all {league.number_of_teams} teams before confirming "
            f"({len(participants)} of {league.number_of_teams} selected)."
        )

    league.teams_confirmed = True
    league.status = League.STATUS_CONFIRMED
    league.save(update_fields=["teams_confirmed", "status", "updated_at"])
    return league


@transaction.atomic
def unlock_league_teams(league_id: int) -> League:
    """Allow unlocking team selection ONLY before fixtures are generated."""
    league = League.objects.select_for_update().get(pk=league_id)
    if league.is_locked_for_team_changes or league.fixtures.exists():
        raise LeagueServiceError(
            "Cannot modify participating teams after fixtures have been generated."
        )
    league.teams_confirmed = False
    league.status = League.STATUS_DRAFT
    league.save(update_fields=["teams_confirmed", "status", "updated_at"])
    return league


def _build_round_robin_schedule(
    teams: List[Team], double_round_robin: bool
) -> List[Tuple[int, int, Optional[Team], List[Tuple[Team, Team]]]]:
    """
    Generate balanced Berger / circle-method round-robin rounds.
    Returns a list of (round_number, leg, bye_team, [(home_team, away_team), ...]).
    """
    slots: List[Optional[Team]] = list(teams)
    if len(slots) % 2 == 1:
        slots.append(None)

    m = len(slots)
    rounds_per_leg = m - 1
    ring = slots[:-1]
    pivot = slots[-1]

    first_leg: List[Tuple[int, int, Optional[Team], List[Tuple[Team, Team]]]] = []

    for r_idx in range(rounds_per_leg):
        round_num = r_idx + 1
        bye_team: Optional[Team] = None
        pairings: List[Tuple[Team, Team]] = []

        # Pair ring[0] with pivot
        first_team = ring[0]
        if pivot is None:
            bye_team = first_team
        elif first_team is None:
            bye_team = pivot
        else:
            if r_idx % 2 == 1:
                pairings.append((pivot, first_team))
            else:
                pairings.append((first_team, pivot))

        # Remaining pairs across the circle
        for i in range(1, m // 2):
            t_a = ring[i]
            t_b = ring[m - 1 - i]
            if t_a is None:
                bye_team = t_b
            elif t_b is None:
                bye_team = t_a
            else:
                if (r_idx + i) % 2 == 0:
                    pairings.append((t_a, t_b))
                else:
                    pairings.append((t_b, t_a))

        first_leg.append((round_num, 1, bye_team, pairings))
        # Rotate ring clockwise: last element moves to index 0
        ring = [ring[-1]] + ring[:-1]

    if not double_round_robin:
        return first_leg

    second_leg: List[Tuple[int, int, Optional[Team], List[Tuple[Team, Team]]]] = []
    for r_idx, (_, _, bye_team, pairings) in enumerate(first_leg):
        round_num = rounds_per_leg + r_idx + 1
        reversed_pairings = [(away, home) for (home, away) in pairings]
        second_leg.append((round_num, 2, bye_team, reversed_pairings))

    return first_leg + second_leg


@transaction.atomic
def generate_league_fixtures(league_id: int) -> List[Fixture]:
    """Generate round-robin fixtures and rounds once participating teams are confirmed."""
    league = League.objects.select_for_update().get(pk=league_id)

    if league.fixtures_generated or league.fixtures.exists():
        raise LeagueServiceError("Fixtures have already been generated for this league.")
    if not league.teams_confirmed:
        raise LeagueServiceError(
            "Confirm participating teams before generating fixtures."
        )

    participants = list(
        league.participants.select_related("team").order_by("seed_order", "id")
    )
    if len(participants) != league.number_of_teams:
        raise LeagueServiceError(
            f"Expected {league.number_of_teams} confirmed teams, found {len(participants)}."
        )

    teams = [p.team for p in participants]
    is_double = league.format == League.FORMAT_DOUBLE
    schedule = _build_round_robin_schedule(teams, double_round_robin=is_double)

    created_fixtures: List[Fixture] = []
    for round_number, leg, bye_team, pairings in schedule:
        LeagueRound.objects.create(
            league=league,
            round_number=round_number,
            leg=leg,
            bye_team=bye_team,
        )
        for sort_idx, (home_team, away_team) in enumerate(pairings):
            fixture = Fixture.objects.create(
                league=league,
                round_number=round_number,
                leg=leg,
                sort_order=sort_idx,
                home_team=home_team,
                away_team=away_team,
                status=Fixture.STATUS_SCHEDULED,
            )
            created_fixtures.append(fixture)

    league.fixtures_generated = True
    league.status = League.STATUS_ACTIVE
    league.save(update_fields=["fixtures_generated", "status", "updated_at"])
    return created_fixtures


def _sync_league_completion_status(league: League):
    """Automatically transition between Active and Completed when all playable fixtures finish."""
    if not league.fixtures_generated or league.status == League.STATUS_ARCHIVED:
        return
    playable = league.fixtures.exclude(status=Fixture.STATUS_CANCELLED)
    total_playable = playable.count()
    completed_count = playable.filter(status=Fixture.STATUS_COMPLETED).count()
    if total_playable > 0 and completed_count == total_playable:
        if league.status != League.STATUS_COMPLETED:
            league.status = League.STATUS_COMPLETED
            league.save(update_fields=["status", "updated_at"])
    else:
        if league.status == League.STATUS_COMPLETED:
            league.status = League.STATUS_ACTIVE
            league.save(update_fields=["status", "updated_at"])


def _parse_optional_datetime(raw_value) -> Optional[datetime]:
    if raw_value in (None, ""):
        return None
    text = str(raw_value).strip()
    if not text:
        return None
    dt = parse_datetime(text)
    if dt is None:
        d = parse_date(text)
        if d is None:
            raise LeagueServiceError("Invalid match date format.")
        dt = datetime(d.year, d.month, d.day, 15, 0)
    if timezone.is_naive(dt):
        dt = timezone.make_aware(dt, timezone.get_current_timezone())
    return dt


@transaction.atomic
def record_fixture_result(
    league_id: int,
    fixture_id: int,
    home_score,
    away_score,
    match_date=None,
    update_match_date: bool = False,
) -> Fixture:
    """Submit or edit match scores for a fixture inside a database transaction."""
    league = League.objects.select_for_update().get(pk=league_id)
    if league.status == League.STATUS_ARCHIVED:
        raise LeagueServiceError("Unarchive this league before editing match results.")

    fixture = Fixture.objects.select_for_update().filter(
        pk=fixture_id, league=league
    ).first()
    if fixture is None:
        raise LeagueServiceError("Fixture not found in this league.")

    hs = _parse_int_bounded(home_score, "Home score", 0, 99)
    aws = _parse_int_bounded(away_score, "Away score", 0, 99)

    fixture.home_score = hs
    fixture.away_score = aws
    fixture.status = Fixture.STATUS_COMPLETED
    if update_match_date:
        fixture.match_date = _parse_optional_datetime(match_date)
    fixture.save()

    _sync_league_completion_status(league)
    return fixture


@transaction.atomic
def delete_fixture_result(league_id: int, fixture_id: int) -> Fixture:
    """Delete a recorded match result, returning the fixture to Scheduled status."""
    league = League.objects.select_for_update().get(pk=league_id)
    if league.status == League.STATUS_ARCHIVED:
        raise LeagueServiceError("Unarchive this league before deleting match results.")

    fixture = Fixture.objects.select_for_update().filter(
        pk=fixture_id, league=league
    ).first()
    if fixture is None:
        raise LeagueServiceError("Fixture not found in this league.")

    fixture.home_score = None
    fixture.away_score = None
    fixture.status = Fixture.STATUS_SCHEDULED
    fixture.save()

    _sync_league_completion_status(league)
    return fixture


@transaction.atomic
def update_fixture_schedule(
    league_id: int,
    fixture_id: int,
    status: Optional[str] = None,
    match_date=None,
    update_match_date: bool = False,
) -> Fixture:
    """Update match date and/or non-completed fixture status (scheduled, postponed, cancelled)."""
    league = League.objects.select_for_update().get(pk=league_id)
    if league.status == League.STATUS_ARCHIVED:
        raise LeagueServiceError("Unarchive this league before updating fixtures.")

    fixture = Fixture.objects.select_for_update().filter(
        pk=fixture_id, league=league
    ).first()
    if fixture is None:
        raise LeagueServiceError("Fixture not found in this league.")

    if status is not None:
        clean_status = str(status).strip().lower()
        if clean_status not in {
            Fixture.STATUS_SCHEDULED,
            Fixture.STATUS_POSTPONED,
            Fixture.STATUS_CANCELLED,
            Fixture.STATUS_COMPLETED,
        }:
            raise LeagueServiceError("Invalid fixture status.")
        if clean_status == Fixture.STATUS_COMPLETED:
            if fixture.home_score is None or fixture.away_score is None:
                raise LeagueServiceError(
                    "Enter both home and away scores to mark a match as Completed."
                )
        else:
            fixture.home_score = None
            fixture.away_score = None
        fixture.status = clean_status

    if update_match_date:
        fixture.match_date = _parse_optional_datetime(match_date)

    fixture.save()
    _sync_league_completion_status(league)
    return fixture


@transaction.atomic
def reorder_round_fixtures(
    league_id: int, round_number: int, fixture_ids: Sequence[int]
) -> List[Fixture]:
    """Reorder fixtures within a round without modifying pairings or teams."""
    league = League.objects.select_for_update().get(pk=league_id)
    if league.status == League.STATUS_ARCHIVED:
        raise LeagueServiceError("Unarchive this league before reordering fixtures.")

    round_fixtures = list(
        Fixture.objects.select_for_update()
        .filter(league=league, round_number=round_number)
        .order_by("sort_order", "id")
    )
    if not round_fixtures:
        raise LeagueServiceError("No fixtures found for the specified round.")

    existing_ids = [f.id for f in round_fixtures]
    try:
        ordered_ids = [int(fid) for fid in fixture_ids]
    except (TypeError, ValueError):
        raise LeagueServiceError("Invalid fixture order list.")

    if len(ordered_ids) != len(existing_ids) or set(ordered_ids) != set(existing_ids):
        raise LeagueServiceError(
            "Fixture order must include every fixture in the round exactly once."
        )

    by_id = {f.id: f for f in round_fixtures}
    for idx, fid in enumerate(ordered_ids):
        f = by_id[fid]
        if f.sort_order != idx:
            f.sort_order = idx
            f.save(update_fields=["sort_order", "updated_at"])

    return [by_id[fid] for fid in ordered_ids]


@transaction.atomic
def archive_league(league_id: int) -> League:
    league = League.objects.select_for_update().get(pk=league_id)
    if league.status != League.STATUS_ARCHIVED:
        league.status = League.STATUS_ARCHIVED
        league.archived_at = timezone.now()
        league.save(update_fields=["status", "archived_at", "updated_at"])
    return league


@transaction.atomic
def unarchive_league(league_id: int) -> League:
    league = League.objects.select_for_update().get(pk=league_id)
    if league.status == League.STATUS_ARCHIVED:
        if not league.fixtures_generated:
            league.status = (
                League.STATUS_CONFIRMED if league.teams_confirmed else League.STATUS_DRAFT
            )
        else:
            playable = league.fixtures.exclude(status=Fixture.STATUS_CANCELLED)
            total_playable = playable.count()
            completed = playable.filter(status=Fixture.STATUS_COMPLETED).count()
            league.status = (
                League.STATUS_COMPLETED
                if total_playable > 0 and completed == total_playable
                else League.STATUS_ACTIVE
            )
        league.archived_at = None
        league.save(update_fields=["status", "archived_at", "updated_at"])
    return league


@transaction.atomic
def delete_league(league_id: int) -> None:
    league = League.objects.select_for_update().get(pk=league_id)
    league.delete()


def _compute_h2h_metrics(
    tied_ids: set, completed_fixtures: Sequence[Fixture], league: League
) -> Dict[int, Tuple[int, int, int]]:
    """Compute mini-table (points, goal difference, goals scored) among tied teams."""
    metrics = {tid: [0, 0, 0] for tid in tied_ids}  # [pts, gd, gf]
    for fx in completed_fixtures:
        if fx.home_team_id in tied_ids and fx.away_team_id in tied_ids:
            hs = fx.home_score or 0
            aws = fx.away_score or 0
            metrics[fx.home_team_id][2] += hs
            metrics[fx.home_team_id][1] += hs - aws
            metrics[fx.away_team_id][2] += aws
            metrics[fx.away_team_id][1] += aws - hs
            if hs > aws:
                metrics[fx.home_team_id][0] += league.win_points
                metrics[fx.away_team_id][0] += league.loss_points
            elif aws > hs:
                metrics[fx.away_team_id][0] += league.win_points
                metrics[fx.home_team_id][0] += league.loss_points
            else:
                metrics[fx.home_team_id][0] += league.draw_points
                metrics[fx.away_team_id][0] += league.draw_points
    return {tid: tuple(vals) for tid, vals in metrics.items()}


def calculate_league_standings(
    league: League,
    participants: Optional[Sequence[LeagueParticipant]] = None,
    fixtures: Optional[Sequence[Fixture]] = None,
) -> List[dict]:
    """
    Dynamically calculate league standings from completed Fixture results.
    Standings are never persisted as the source of truth.
    """
    if participants is None:
        participants = list(
            league.participants.select_related("team").order_by("seed_order", "id")
        )
    if fixtures is None:
        fixtures = list(
            league.fixtures.select_related("home_team", "away_team").order_by(
                "round_number", "sort_order", "id"
            )
        )

    table: Dict[int, dict] = {}
    for p in participants:
        t = p.team
        table[t.id] = {
            "team_id": t.id,
            "team": t.to_dict(),
            "played": 0,
            "won": 0,
            "drawn": 0,
            "lost": 0,
            "gf": 0,
            "ga": 0,
            "gd": 0,
            "points": 0,
            "away_goals": 0,
            "form": [],
            "form_details": [],
        }

    completed_fixtures = sorted(
        [
            f
            for f in fixtures
            if f.status == Fixture.STATUS_COMPLETED
            and f.home_score is not None
            and f.away_score is not None
        ],
        key=lambda f: (f.round_number, f.sort_order, f.id),
    )

    for fx in completed_fixtures:
        home_row = table.get(fx.home_team_id)
        away_row = table.get(fx.away_team_id)
        if home_row is None or away_row is None:
            continue

        hs = int(fx.home_score)
        aws = int(fx.away_score)

        home_row["played"] += 1
        away_row["played"] += 1
        home_row["gf"] += hs
        home_row["ga"] += aws
        away_row["gf"] += aws
        away_row["ga"] += hs
        away_row["away_goals"] += aws

        if hs > aws:
            home_outcome, away_outcome = "W", "L"
            home_row["won"] += 1
            home_row["points"] += league.win_points
            away_row["lost"] += 1
            away_row["points"] += league.loss_points
        elif aws > hs:
            home_outcome, away_outcome = "L", "W"
            away_row["won"] += 1
            away_row["points"] += league.win_points
            home_row["lost"] += 1
            home_row["points"] += league.loss_points
        else:
            home_outcome, away_outcome = "D", "D"
            home_row["drawn"] += 1
            away_row["drawn"] += 1
            home_row["points"] += league.draw_points
            away_row["points"] += league.draw_points

        home_row["form"].append(home_outcome)
        away_row["form"].append(away_outcome)
        home_row["form_details"].append(
            {
                "outcome": home_outcome,
                "round_number": fx.round_number,
                "opponent": fx.away_team.name,
                "team_score": hs,
                "opponent_score": aws,
                "venue": "H",
                "tooltip": f"R{fx.round_number} vs {fx.away_team.name} (H) {hs}-{aws}",
                "is_latest": False,
            }
        )
        away_row["form_details"].append(
            {
                "outcome": away_outcome,
                "round_number": fx.round_number,
                "opponent": fx.home_team.name,
                "team_score": aws,
                "opponent_score": hs,
                "venue": "A",
                "tooltip": f"R{fx.round_number} @ {fx.home_team.name} (A) {aws}-{hs}",
                "is_latest": False,
            }
        )

    rows = list(table.values())
    for row in rows:
        row["gd"] = row["gf"] - row["ga"]
        row["form"] = row["form"][-5:]
        recent_details = row["form_details"][-5:]
        for idx, item in enumerate(recent_details):
            is_latest = idx == len(recent_details) - 1
            item["is_latest"] = is_latest
            if is_latest:
                item["tooltip"] = f"Latest · {item['tooltip']}"
        row["form_details"] = recent_details

    # Group by (points, gd, gf) descending to apply configurable 4th tie-breaker cleanly
    buckets: Dict[Tuple[int, int, int], List[dict]] = {}
    for row in rows:
        key = (row["points"], row["gd"], row["gf"])
        buckets.setdefault(key, []).append(row)

    sorted_rows: List[dict] = []
    for key in sorted(buckets.keys(), reverse=True):
        group = buckets[key]
        if len(group) == 1:
            sorted_rows.extend(group)
            continue

        if league.tie_breaker == League.TIE_BREAKER_H2H:
            tied_ids = {r["team_id"] for r in group}
            h2h = _compute_h2h_metrics(tied_ids, completed_fixtures, league)
            group.sort(
                key=lambda r: (
                    -h2h[r["team_id"]][0],
                    -h2h[r["team_id"]][1],
                    -h2h[r["team_id"]][2],
                    -r["won"],
                    r["ga"],
                    r["team"]["name"].lower(),
                )
            )
        elif league.tie_breaker == League.TIE_BREAKER_WINS:
            group.sort(key=lambda r: (-r["won"], r["team"]["name"].lower()))
        elif league.tie_breaker == League.TIE_BREAKER_AWAY_GOALS:
            group.sort(key=lambda r: (-r["away_goals"], -r["won"], r["team"]["name"].lower()))
        elif league.tie_breaker == League.TIE_BREAKER_GOALS_AGAINST:
            group.sort(key=lambda r: (r["ga"], -r["won"], r["team"]["name"].lower()))
        else:
            group.sort(key=lambda r: r["team"]["name"].lower())

        sorted_rows.extend(group)

    for idx, row in enumerate(sorted_rows, start=1):
        row["position"] = idx

    return sorted_rows


def calculate_team_performance(
    league: League,
    team_id: int,
    standings: Optional[List[dict]] = None,
    fixtures: Optional[Sequence[Fixture]] = None,
) -> Optional[dict]:
    """Return full performance stats and match history for one team in a league."""
    if standings is None:
        standings = calculate_league_standings(league, fixtures=fixtures)

    row = next((r for r in standings if r["team_id"] == team_id), None)
    if row is None:
        return None

    if fixtures is None:
        fixtures = list(
            league.fixtures.select_related("home_team", "away_team").order_by(
                "round_number", "sort_order", "id"
            )
        )

    matches = []
    for fx in fixtures:
        if fx.home_team_id != team_id and fx.away_team_id != team_id:
            continue
        is_home = fx.home_team_id == team_id
        opponent = fx.away_team if is_home else fx.home_team
        team_score = fx.home_score if is_home else fx.away_score
        opp_score = fx.away_score if is_home else fx.home_score

        team_outcome = None
        if fx.status == Fixture.STATUS_COMPLETED and team_score is not None and opp_score is not None:
            if team_score > opp_score:
                team_outcome = "W"
            elif team_score < opp_score:
                team_outcome = "L"
            else:
                team_outcome = "D"

        matches.append(
            {
                "fixture_id": fx.id,
                "round_number": fx.round_number,
                "leg": fx.leg,
                "venue": "Home" if is_home else "Away",
                "is_home": is_home,
                "opponent": opponent.to_dict(),
                "team_score": team_score,
                "opponent_score": opp_score,
                "home_score": fx.home_score,
                "away_score": fx.away_score,
                "status": fx.status,
                "status_label": fx.get_status_display(),
                "outcome": team_outcome,
                "match_date_display": fx.match_date.strftime("%b %d, %Y %H:%M")
                if fx.match_date
                else "",
            }
        )

    return {
        **row,
        "matches": matches,
    }


def calculate_league_statistics(
    league: League,
    standings: Optional[List[dict]] = None,
    fixtures: Optional[Sequence[Fixture]] = None,
) -> dict:
    """Compute overview counts and league-wide scoring/defensive statistics."""
    if fixtures is None:
        fixtures = list(
            league.fixtures.select_related("home_team", "away_team").order_by(
                "round_number", "sort_order", "id"
            )
        )
    if standings is None:
        standings = calculate_league_standings(league, fixtures=fixtures)

    total_fixtures = len(fixtures)
    completed = [
        f
        for f in fixtures
        if f.status == Fixture.STATUS_COMPLETED
        and f.home_score is not None
        and f.away_score is not None
    ]
    scheduled_count = sum(1 for f in fixtures if f.status == Fixture.STATUS_SCHEDULED)
    postponed_count = sum(1 for f in fixtures if f.status == Fixture.STATUS_POSTPONED)
    cancelled_count = sum(1 for f in fixtures if f.status == Fixture.STATUS_CANCELLED)
    completed_count = len(completed)
    remaining_count = scheduled_count + postponed_count
    playable_count = total_fixtures - cancelled_count
    completion_pct = (
        round((completed_count / playable_count) * 100.0, 1)
        if playable_count > 0
        else 0.0
    )

    total_goals = sum((f.home_score or 0) + (f.away_score or 0) for f in completed)
    avg_goals = round(total_goals / completed_count, 2) if completed_count > 0 else 0.0

    highest_scoring_match = None
    if completed:
        top_fx = max(
            completed,
            key=lambda f: (
                (f.home_score or 0) + (f.away_score or 0),
                max(f.home_score or 0, f.away_score or 0),
                -f.round_number,
                -f.id,
            ),
        )
        highest_scoring_match = {
            **top_fx.to_dict(),
            "total_goals": (top_fx.home_score or 0) + (top_fx.away_score or 0),
        }

    played_rows = [r for r in standings if r["played"] > 0]
    top_scoring_team = None
    best_defensive_team = None
    if played_rows:
        top_attack_row = max(
            played_rows, key=lambda r: (r["gf"], r["gd"], r["points"], -r["position"])
        )
        top_scoring_team = {
            "team": top_attack_row["team"],
            "gf": top_attack_row["gf"],
            "played": top_attack_row["played"],
        }
        best_def_row = min(
            played_rows, key=lambda r: (r["ga"], -r["gd"], -r["points"], r["position"])
        )
        best_defensive_team = {
            "team": best_def_row["team"],
            "ga": best_def_row["ga"],
            "played": best_def_row["played"],
        }

    return {
        "total_fixtures": total_fixtures,
        "completed_matches": completed_count,
        "scheduled_matches": scheduled_count,
        "postponed_matches": postponed_count,
        "cancelled_matches": cancelled_count,
        "remaining_matches": remaining_count,
        "playable_matches": playable_count,
        "completion_percentage": completion_pct,
        "total_goals": total_goals,
        "average_goals_per_match": avg_goals,
        "average_goals_display": f"{avg_goals:.2f}",
        "highest_scoring_match": highest_scoring_match,
        "top_scoring_team": top_scoring_team,
        "best_defensive_team": best_defensive_team,
    }


def calculate_league_finale(
    league: League,
    standings: List[dict],
    stats: dict,
    fixtures: Sequence[Fixture],
) -> Optional[dict]:
    """
    Build podium winners, season awards, and data-driven football roasts once all
    playable fixtures in the league have been completed.
    """
    is_finished = bool(
        league.fixtures_generated
        and stats.get("playable_matches", 0) > 0
        and stats.get("completed_matches", 0) == stats.get("playable_matches", 0)
    )
    if not is_finished or not standings:
        return None

    medal_labels = {1: "Champion", 2: "Runner-Up", 3: "3rd Place"}
    podium = []
    for row in standings[:3]:
        rank = row["position"]
        podium.append(
            {
                "rank": rank,
                "medal_label": medal_labels.get(rank, f"#{rank}"),
                "team": row["team"],
                "points": row["points"],
                "played": row["played"],
                "won": row["won"],
                "drawn": row["drawn"],
                "lost": row["lost"],
                "gf": row["gf"],
                "ga": row["ga"],
                "gd": row["gd"],
                "gd_display": f"+{row['gd']}" if row["gd"] > 0 else str(row["gd"]),
                "form": row["form"],
            }
        )

    completed_fixtures = [
        f
        for f in fixtures
        if f.status == Fixture.STATUS_COMPLETED
        and f.home_score is not None
        and f.away_score is not None
    ]

    clean_sheets: Dict[int, int] = {r["team_id"]: 0 for r in standings}
    biggest_win = None
    best_margin = 0
    total_draws = 0
    for fx in completed_fixtures:
        hs = int(fx.home_score)
        aws = int(fx.away_score)
        if aws == 0 and fx.home_team_id in clean_sheets:
            clean_sheets[fx.home_team_id] += 1
        if hs == 0 and fx.away_team_id in clean_sheets:
            clean_sheets[fx.away_team_id] += 1
        if hs == aws:
            total_draws += 1
        margin = abs(hs - aws)
        if margin > best_margin:
            best_margin = margin
            home_won = hs > aws
            winner = fx.home_team if home_won else fx.away_team
            loser = fx.away_team if home_won else fx.home_team
            biggest_win = {
                "round_number": fx.round_number,
                "winner": winner.to_dict(),
                "loser": loser.to_dict(),
                "winner_score": hs if home_won else aws,
                "loser_score": aws if home_won else hs,
                "margin": margin,
            }

    clean_sheet_leader = None
    if clean_sheets:
        cs_row = max(
            standings,
            key=lambda r: (clean_sheets.get(r["team_id"], 0), -r["ga"], -r["position"]),
        )
        cs_count = clean_sheets.get(cs_row["team_id"], 0)
        if cs_count > 0:
            clean_sheet_leader = {
                "team": cs_row["team"],
                "clean_sheets": cs_count,
            }

    champion = standings[0]
    roasts: List[dict] = []

    # 1. Wooden spoon / bottom of table roast
    if len(standings) >= 2:
        last_row = standings[-1]
        last_name = last_row["team"]["name"]
        if last_row["points"] == 0:
            roasts.append(
                {
                    "tag": "0 Points Club",
                    "tone": "rose",
                    "team": last_row["team"],
                    "headline": f"{last_name} forgot the points at home",
                    "body": (
                        f"Zero points across {last_row['played']} matches "
                        f"({last_row['gf']} GF, {last_row['ga']} GA). "
                        "Strictly showed up for the cardio and post-match oranges."
                    ),
                }
            )
        elif last_row["won"] == 0:
            roasts.append(
                {
                    "tag": "Winless Season",
                    "tone": "rose",
                    "team": last_row["team"],
                    "headline": f"{last_name} treated wins like DLC",
                    "body": (
                        f"Finished #{last_row['position']} with {last_row['points']} pts and 0 wins "
                        f"in {last_row['played']} games ({last_row['drawn']}D, {last_row['lost']}L)."
                    ),
                }
            )
        else:
            gd_str = f"+{last_row['gd']}" if last_row["gd"] > 0 else str(last_row["gd"])
            roasts.append(
                {
                    "tag": "Wooden Spoon",
                    "tone": "rose",
                    "team": last_row["team"],
                    "headline": f"{last_name} held the table up from underneath",
                    "body": (
                        f"Finished dead last (#{last_row['position']}) with {last_row['points']} pts "
                        f"and a {gd_str} goal difference. Somebody send a rescue flare."
                    ),
                }
            )

    # 2. Biggest blowout roast
    if biggest_win and biggest_win["margin"] >= 3:
        loser = biggest_win["loser"]
        winner = biggest_win["winner"]
        roasts.append(
            {
                "tag": "Controller Disconnected",
                "tone": "amber",
                "team": loser,
                "headline": f"{loser['name']} caught a {biggest_win['winner_score']}-{biggest_win['loser_score']} clinic",
                "body": (
                    f"{winner['name']} dismantled {loser['name']} by {biggest_win['margin']} goals "
                    f"in Round {biggest_win['round_number']}. Someone definitely unplugged the controller."
                ),
            }
        )

    # 3. Leakiest defense roast
    played_rows = [r for r in standings if r["played"] > 0]
    if played_rows:
        leakiest = max(played_rows, key=lambda r: (r["ga"], -r["gf"], r["position"]))
        if leakiest["ga"] >= 3 and leakiest["team_id"] != champion["team_id"]:
            ga_avg = leakiest["ga"] / max(1, leakiest["played"])
            roasts.append(
                {
                    "tag": "Open Door Policy",
                    "tone": "rose",
                    "team": leakiest["team"],
                    "headline": f"{leakiest['team']['name']} turned defense into a charity",
                    "body": (
                        f"Conceded {leakiest['ga']} goals in {leakiest['played']} games "
                        f"({ga_avg:.1f} per match). Opposing strikers are still sending thank-you cards."
                    ),
                }
            )

    # 4. Goal-shy attack roast
    if played_rows and len(standings) >= 3:
        shyest = min(played_rows, key=lambda r: (r["gf"], -r["ga"], -r["position"]))
        if shyest["team_id"] != champion["team_id"] and (
            shyest["gf"] == 0 or shyest["gf"] <= shyest["played"] // 2
        ):
            if shyest["gf"] == 0:
                roasts.append(
                    {
                        "tag": "Shooting Blanks",
                        "tone": "amber",
                        "team": shyest["team"],
                        "headline": f"{shyest['team']['name']} didn't trouble the net once",
                        "body": (
                            f"0 goals in {shyest['played']} matches. The crossbar owes them rent "
                            "and the goalkeeper barely broke a sweat."
                        ),
                    }
                )
            else:
                roasts.append(
                    {
                        "tag": "Goal Shortage",
                        "tone": "amber",
                        "team": shyest["team"],
                        "headline": f"{shyest['team']['name']} misplaced the shooting boots",
                        "body": (
                            f"Managed just {shyest['gf']} goal(s) across {shyest['played']} games — "
                            "allergic to the penalty box."
                        ),
                    }
                )

    # 5. Star-rating reality check (overrated favorite or underdog giant-slayer)
    if len(standings) >= 2:
        max_stars = max(Decimal(r["team"]["strength"]) for r in standings)
        top_rated_non_champs = [
            r
            for r in standings
            if Decimal(r["team"]["strength"]) == max_stars and r["position"] > 1
        ]
        if top_rated_non_champs:
            flop = max(top_rated_non_champs, key=lambda r: r["position"])
            roasts.append(
                {
                    "tag": "Rating Fraud Alert",
                    "tone": "cyan",
                    "team": flop["team"],
                    "headline": f"{flop['team']['name']} ({flop['team']['strength']}★) fumbled the favorites tag",
                    "body": (
                        f"Walked in among the highest-rated squads at {flop['team']['strength']}★ "
                        f"and still finished #{flop['position']} with {flop['points']} pts."
                    ),
                }
            )
        elif Decimal(champion["team"]["strength"]) < max_stars:
            roasts.append(
                {
                    "tag": "Giant Killer",
                    "tone": "emerald",
                    "team": champion["team"],
                    "headline": f"{champion['team']['name']} tore up the star ratings",
                    "body": (
                        f"Entered at {champion['team']['strength']}★ against {max_stars:.1f}★ heavyweights "
                        "and walked off with the trophy anyway."
                    ),
                }
            )

    # 6. Draw merchant roast
    if played_rows:
        draw_king = max(played_rows, key=lambda r: (r["drawn"], r["points"]))
        if draw_king["drawn"] >= 2 and draw_king["drawn"] * 2 >= draw_king["played"]:
            roasts.append(
                {
                    "tag": "Draw Merchant",
                    "tone": "cyan",
                    "team": draw_king["team"],
                    "headline": f"{draw_king['team']['name']} couldn't pick a side",
                    "body": (
                        f"Shared the points in {draw_king['drawn']} of {draw_king['played']} matches — "
                        "diplomacy FC."
                    ),
                }
            )

    # 7. Title race drama / Champion flex
    if len(standings) >= 2:
        runner_up = standings[1]
        if champion["points"] == runner_up["points"]:
            roasts.append(
                {
                    "tag": "Tie-Breaker Heartbreak",
                    "tone": "gold",
                    "team": runner_up["team"],
                    "headline": f"{runner_up['team']['name']} lost the crown on tie-breakers",
                    "body": (
                        f"Finished level on {champion['points']} pts with {champion['team']['name']} "
                        f"but fell short on tie-breakers. That missed sitter will haunt group chats."
                    ),
                }
            )
        elif champion["points"] - runner_up["points"] == 1:
            roasts.append(
                {
                    "tag": "1-Point Heartbreak",
                    "tone": "gold",
                    "team": runner_up["team"],
                    "headline": f"{runner_up['team']['name']} missed the trophy by a whisker",
                    "body": (
                        f"Finished with {runner_up['points']} pts to {champion['team']['name']}'s "
                        f"{champion['points']} pts. Close enough to smell the confetti."
                    ),
                }
            )
        elif champion["lost"] == 0:
            roasts.append(
                {
                    "tag": "The Invincibles",
                    "tone": "gold",
                    "team": champion["team"],
                    "headline": f"{champion['team']['name']} went unbeaten all season",
                    "body": (
                        f"{champion['won']}W-{champion['drawn']}D-0L with {champion['gf']} goals scored. "
                        "Everyone else was strictly playing for silver."
                    ),
                }
            )
        else:
            roasts.append(
                {
                    "tag": "Crown Claimed",
                    "tone": "gold",
                    "team": champion["team"],
                    "headline": f"{champion['team']['name']} own the bragging rights",
                    "body": (
                        f"Wrapped up the league with {champion['points']} pts ({champion['won']}W-{champion['drawn']}D-{champion['lost']}L) "
                        "and left the rest arguing over excuses."
                    ),
                }
            )

    return {
        "champion": champion,
        "podium": podium,
        "awards": {
            "golden_boot": stats.get("top_scoring_team"),
            "golden_glove": (
                {
                    **(stats.get("best_defensive_team") or {}),
                    "clean_sheets": clean_sheets.get(
                        stats["best_defensive_team"]["team"]["id"], 0
                    ),
                }
                if stats.get("best_defensive_team")
                else None
            ),
            "clean_sheet_leader": clean_sheet_leader,
            "biggest_win": biggest_win,
            "highest_scoring_match": stats.get("highest_scoring_match"),
            "total_draws": total_draws,
            "invincible_champion": champion["lost"] == 0,
        },
        "roasts": roasts[:6],
    }


def get_league_dashboard_data(league: League, selected_team_id: Optional[int] = None) -> dict:
    """Assemble full dashboard payload (overview, standings, rounds/fixtures, team performance, stats)."""
    participants = list(
        league.participants.select_related("team").order_by("seed_order", "id")
    )
    rounds = list(
        league.rounds.select_related("bye_team").order_by("round_number")
    )
    fixtures = list(
        league.fixtures.select_related("home_team", "away_team").order_by(
            "round_number", "sort_order", "id"
        )
    )

    standings = calculate_league_standings(
        league, participants=participants, fixtures=fixtures
    )
    stats = calculate_league_statistics(
        league, standings=standings, fixtures=fixtures
    )
    finale = calculate_league_finale(
        league, standings=standings, stats=stats, fixtures=fixtures
    )

    fixtures_by_round: Dict[int, List[dict]] = {}
    for fx in fixtures:
        fixtures_by_round.setdefault(fx.round_number, []).append(fx.to_dict())

    rounds_payload = []
    if rounds:
        for rnd in rounds:
            rounds_payload.append(
                {
                    "round_number": rnd.round_number,
                    "leg": rnd.leg,
                    "bye_team": rnd.bye_team.to_dict() if rnd.bye_team else None,
                    "fixtures": fixtures_by_round.get(rnd.round_number, []),
                }
            )
    else:
        for r_num in sorted(fixtures_by_round.keys()):
            fxs = fixtures_by_round[r_num]
            rounds_payload.append(
                {
                    "round_number": r_num,
                    "leg": fxs[0]["leg"] if fxs else 1,
                    "bye_team": None,
                    "fixtures": fxs,
                }
            )

    if selected_team_id is None and standings:
        selected_team_id = standings[0]["team_id"]

    team_performances = {}
    for row in standings:
        tid = row["team_id"]
        team_performances[tid] = calculate_team_performance(
            league, tid, standings=standings, fixtures=fixtures
        )

    selected_performance = (
        team_performances.get(selected_team_id)
        if selected_team_id is not None
        else None
    )

    return {
        "league": {
            "id": league.id,
            "name": league.name,
            "format": league.format,
            "format_label": league.format_label,
            "number_of_teams": league.number_of_teams,
            "gender": league.gender,
            "gender_label": league.gender_label,
            "team_type": league.team_type,
            "team_type_label": league.team_type_label,
            "min_strength": f"{league.min_strength:.1f}",
            "max_strength": f"{league.max_strength:.1f}",
            "country_filter": league.country_filter,
            "division_filter": league.division_filter,
            "win_points": league.win_points,
            "draw_points": league.draw_points,
            "loss_points": league.loss_points,
            "tie_breaker": league.tie_breaker,
            "tie_breaker_label": league.tie_breaker_label,
            "status": league.status,
            "status_label": league.status_label,
            "teams_confirmed": league.teams_confirmed,
            "fixtures_generated": league.fixtures_generated,
            "share_token": str(league.share_token),
            "is_public": league.is_public,
        },
        "participants": [p.team.to_dict() for p in participants],
        "standings": standings,
        "rounds": rounds_payload,
        "statistics": stats,
        "finale": finale,
        "team_performances": team_performances,
        "selected_team_id": selected_team_id,
        "selected_performance": selected_performance,
    }
