import random
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Dict, List, Optional, Set, Tuple

from django.db import transaction
from django.db.models import Q

from generator.models import (
    ExcludedPairing,
    ExcludedTeam,
    GeneratedMatch,
    GenerationBatch,
    Team,
    UserPreferences,
)

MAX_BATCH_SIZE = 20
EXACT_ENUMERATION_PAIR_LIMIT = 25000
VALID_STAR_STEPS = {Decimal("0.5") * i for i in range(1, 11)}


@dataclass
class GenerationParams:
    gender: str = UserPreferences.GENDER_FILTER_MEN
    team_type: str = UserPreferences.TEAM_TYPE_ALL
    min_strength: Decimal = Decimal("0.5")
    max_strength: Decimal = Decimal("5.0")
    country: str = ""
    division: str = ""
    count: int = 1
    exclude_previous: bool = False
    exclude_played_teams: bool = False
    locked_home_team_id: Optional[int] = None
    action_mode: str = "generate"
    validation_error: str = ""


@dataclass
class GenerationResult:
    success: bool
    matches: List[dict] = field(default_factory=list)
    batch_code: str = ""
    requested_count: int = 1
    generated_count: int = 0
    available_count: int = 0
    partial: bool = False
    error_message: str = ""
    info_message: str = ""
    exclude_previous: bool = False
    exclude_played_teams: bool = False
    excluded_total_count: int = 0
    excluded_teams_count: int = 0
    excluded_current_session_count: int = 0
    excluded_previous_session_count: int = 0
    history_total_count: int = 0
    current_session_history_count: int = 0
    previous_session_history_count: int = 0


def canonical_pair(team_a_id: int, team_b_id: int) -> Tuple[int, int]:
    return (team_a_id, team_b_id) if team_a_id < team_b_id else (team_b_id, team_a_id)


def comb2(n: int) -> int:
    return (n * (n - 1)) // 2 if n >= 2 else 0


def parse_strength(raw_value, default: Decimal) -> Decimal:
    """Parse a star rating string/number into an exact 1-decimal Decimal in [0.5, 5.0]."""
    try:
        val = Decimal(str(raw_value).strip())
    except (InvalidOperation, ValueError, TypeError):
        return default
    snapped = (val * 2).quantize(Decimal("1"), rounding=ROUND_HALF_UP) / Decimal("2")
    if snapped < Decimal("0.5"):
        return Decimal("0.5")
    if snapped > Decimal("5.0"):
        return Decimal("5.0")
    return snapped.quantize(Decimal("0.1"))


def parse_strength_strict(raw_value) -> Optional[Decimal]:
    """Validate that raw_value is an exact 0.5-increment star rating between 0.5 and 5.0."""
    try:
        val = Decimal(str(raw_value).strip()).quantize(Decimal("0.1"))
    except (InvalidOperation, ValueError, TypeError):
        return None
    if val not in VALID_STAR_STEPS:
        return None
    return val


def _parse_bool(raw_val, default: bool) -> bool:
    if raw_val is None:
        return default
    if isinstance(raw_val, str):
        return raw_val.lower().strip() in {"1", "true", "yes", "on"}
    return bool(raw_val)


def sanitize_params(
    raw: dict,
    fallback_exclude: bool = False,
    fallback_exclude_teams: bool = False,
) -> GenerationParams:
    gender = str(raw.get("gender", UserPreferences.GENDER_FILTER_MEN)).lower().strip()
    if gender not in {
        UserPreferences.GENDER_FILTER_MEN,
        UserPreferences.GENDER_FILTER_WOMEN,
        UserPreferences.GENDER_FILTER_MIXED,
    }:
        gender = UserPreferences.GENDER_FILTER_MEN

    team_type = str(raw.get("team_type", UserPreferences.TEAM_TYPE_ALL)).lower().strip()
    if team_type not in {
        UserPreferences.TEAM_TYPE_ALL,
        UserPreferences.TEAM_TYPE_CLUB,
        UserPreferences.TEAM_TYPE_COUNTRY,
    }:
        team_type = UserPreferences.TEAM_TYPE_ALL

    validation_error = ""
    raw_min = raw.get("min_strength", "0.5")
    raw_max = raw.get("max_strength", "5.0")
    min_strength = parse_strength_strict(raw_min)
    max_strength = parse_strength_strict(raw_max)

    if min_strength is None or max_strength is None:
        min_strength = parse_strength(raw_min, Decimal("0.5"))
        max_strength = parse_strength(raw_max, Decimal("5.0"))
        validation_error = "Star ratings must be valid 0.5 increments between 0.5 and 5.0."
    elif min_strength > max_strength:
        validation_error = "Minimum star rating cannot be greater than maximum star rating."

    country = str(raw.get("country", "") or "").strip()
    division = str(raw.get("division", "") or "").strip()

    try:
        count = int(raw.get("count", 1))
    except (ValueError, TypeError):
        count = 1
    count = max(1, min(MAX_BATCH_SIZE, count))

    exclude_previous = _parse_bool(raw.get("exclude_previous"), fallback_exclude)
    exclude_played_teams = _parse_bool(
        raw.get("exclude_played_teams"), fallback_exclude_teams
    )

    raw_locked = raw.get("locked_home_team_id") or raw.get("team")
    locked_home_team_id = None
    if raw_locked not in (None, "", "null"):
        try:
            locked_home_team_id = int(raw_locked)
        except (ValueError, TypeError):
            locked_home_team_id = None

    action_mode = str(raw.get("action_mode", "generate")).lower().strip()
    if action_mode not in {"generate", "shuffle"}:
        action_mode = "generate"

    return GenerationParams(
        gender=gender,
        team_type=team_type,
        min_strength=min_strength,
        max_strength=max_strength,
        country=country,
        division=division,
        count=count,
        exclude_previous=exclude_previous,
        exclude_played_teams=exclude_played_teams,
        locked_home_team_id=locked_home_team_id,
        action_mode=action_mode,
        validation_error=validation_error,
    )


def get_filter_options(
    gender: str = UserPreferences.GENDER_FILTER_MEN,
    team_type: str = UserPreferences.TEAM_TYPE_ALL,
    country: str = "",
) -> Dict[str, object]:
    """Return available countries and divisions matching the selected gender and team type."""
    qs = Team.objects.filter(is_active=True)
    if gender in {Team.GENDER_MEN, Team.GENDER_WOMEN}:
        qs = qs.filter(gender=gender)
    if team_type in {Team.CATEGORY_CLUB, Team.CATEGORY_COUNTRY}:
        qs = qs.filter(category=team_type)

    countries = list(qs.values_list("country", flat=True).distinct().order_by("country"))

    divisions: List[str] = []
    if country and country in countries:
        divisions = list(
            qs.filter(country=country)
            .values_list("division", flat=True)
            .distinct()
            .order_by("division")
        )

    return {
        "countries": countries,
        "divisions": divisions,
        "auto_division": divisions[0] if len(divisions) == 1 else "",
        "division_disabled": len(divisions) <= 1,
    }


def filter_eligible_teams(
    gender: str = UserPreferences.GENDER_FILTER_MEN,
    team_type: str = UserPreferences.TEAM_TYPE_ALL,
    min_strength: Decimal = Decimal("0.5"),
    max_strength: Decimal = Decimal("5.0"),
    country: str = "",
    division: str = "",
    search_query: str = "",
    extra_filter: Optional[dict] = None,
) -> List[Team]:
    """Fetch active teams matching all filters with strict inclusive Decimal star-rating bounds."""
    qs = Team.objects.filter(
        is_active=True,
        strength__gte=min_strength,
        strength__lte=max_strength,
    )
    if gender in {Team.GENDER_MEN, Team.GENDER_WOMEN}:
        qs = qs.filter(gender=gender)
    if team_type in {Team.CATEGORY_CLUB, Team.CATEGORY_COUNTRY}:
        qs = qs.filter(category=team_type)
    if country:
        qs = qs.filter(country=country)
    if division:
        qs = qs.filter(division=division)
    if search_query:
        q = search_query.strip()
        if q:
            qs = qs.filter(
                Q(name__icontains=q) | Q(country__icontains=q) | Q(division__icontains=q)
            )
    if extra_filter:
        qs = qs.filter(**extra_filter)

    # Secondary Python Decimal guard prevents any SQLite numeric/rounding discrepancy
    return [
        t
        for t in qs
        if min_strength <= Decimal(str(t.strength)) <= max_strength
    ]


def _build_filtered_teams(params: GenerationParams, extra_filter=None) -> List[Team]:
    """Fetch active teams with strictly enforced inclusive Decimal star-rating boundaries."""
    return filter_eligible_teams(
        gender=params.gender,
        team_type=params.team_type,
        min_strength=params.min_strength,
        max_strength=params.max_strength,
        country=params.country,
        division=params.division,
        extra_filter=extra_filter,
    )


def _sample_disjoint_category_pairs(
    clubs: List[Team],
    countries: List[Team],
    excluded_pairs: Set[Tuple[int, int]],
    target_count: int,
) -> List[Tuple[Team, Team]]:
    """
    Sample mutually disjoint same-category pairs so no individual team appears more than once.
    Also respects excluded_pairs if both restrictions are enabled simultaneously.
    """
    all_disjoint_pairs: List[Tuple[Team, Team]] = []

    for pool in (clubs, countries):
        shuffled = list(pool)
        random.shuffle(shuffled)
        used_ids: Set[int] = set()
        n = len(shuffled)
        for i in range(n):
            if shuffled[i].id in used_ids:
                continue
            for j in range(i + 1, n):
                if shuffled[j].id in used_ids:
                    continue
                if excluded_pairs and canonical_pair(shuffled[i].id, shuffled[j].id) in excluded_pairs:
                    continue
                used_ids.add(shuffled[i].id)
                used_ids.add(shuffled[j].id)
                if random.random() < 0.5:
                    all_disjoint_pairs.append((shuffled[i], shuffled[j]))
                else:
                    all_disjoint_pairs.append((shuffled[j], shuffled[i]))
                break

    if not all_disjoint_pairs:
        return []
    random.shuffle(all_disjoint_pairs)
    return all_disjoint_pairs[:target_count]


def _sample_category_pairs(
    clubs: List[Team],
    countries: List[Team],
    excluded_pairs: Set[Tuple[int, int]],
    target_count: int,
) -> List[Tuple[Team, Team]]:
    """Sample unique same-category team pairs without infinite loops or Club-vs-Country mixes."""
    club_by_id = {t.id: t for t in clubs}
    country_by_id = {t.id: t for t in countries}

    club_ids = list(club_by_id.keys())
    country_ids = list(country_by_id.keys())

    club_id_set = set(club_ids)
    country_id_set = set(country_ids)

    excluded_club = {
        (a, b) for (a, b) in excluded_pairs if a in club_id_set and b in club_id_set
    }
    excluded_country = {
        (a, b) for (a, b) in excluded_pairs if a in country_id_set and b in country_id_set
    }

    avail_clubs = comb2(len(club_ids)) - len(excluded_club)
    avail_countries = comb2(len(country_ids)) - len(excluded_country)
    total_avail = avail_clubs + avail_countries

    if total_avail <= 0 or target_count <= 0:
        return []

    target_count = min(target_count, total_avail)

    if total_avail <= EXACT_ENUMERATION_PAIR_LIMIT or target_count > total_avail * 0.2:
        all_valid: List[Tuple[int, int]] = []
        for group_ids, group_excl in ((club_ids, excluded_club), (country_ids, excluded_country)):
            n = len(group_ids)
            for i in range(n):
                id_i = group_ids[i]
                for j in range(i + 1, n):
                    pair = canonical_pair(id_i, group_ids[j])
                    if pair not in group_excl:
                        all_valid.append(pair)
        chosen = random.sample(all_valid, target_count)
        team_lookup = {**club_by_id, **country_by_id}
        result = []
        for a_id, b_id in chosen:
            if random.random() < 0.5:
                result.append((team_lookup[a_id], team_lookup[b_id]))
            else:
                result.append((team_lookup[b_id], team_lookup[a_id]))
        return result

    chosen_keys: Set[Tuple[int, int]] = set()
    chosen_pairs: List[Tuple[Team, Team]] = []
    seen_all = excluded_club | excluded_country
    max_probes = target_count * 50

    groups = []
    weights = []
    if avail_clubs > 0:
        groups.append((club_ids, club_by_id))
        weights.append(avail_clubs)
    if avail_countries > 0:
        groups.append((country_ids, country_by_id))
        weights.append(avail_countries)

    probes = 0
    while len(chosen_pairs) < target_count and probes < max_probes:
        probes += 1
        group_ids, group_map = random.choices(groups, weights=weights, k=1)[0]
        a_id, b_id = random.sample(group_ids, 2)
        key = canonical_pair(a_id, b_id)
        if key in seen_all or key in chosen_keys:
            continue
        chosen_keys.add(key)
        if random.random() < 0.5:
            chosen_pairs.append((group_map[a_id], group_map[b_id]))
        else:
            chosen_pairs.append((group_map[b_id], group_map[a_id]))

    if len(chosen_pairs) < target_count:
        remaining = []
        for group_ids, group_map in groups:
            n = len(group_ids)
            for i in range(n):
                for j in range(i + 1, n):
                    key = canonical_pair(group_ids[i], group_ids[j])
                    if key not in seen_all and key not in chosen_keys:
                        remaining.append((group_map, key))
        needed = min(target_count - len(chosen_pairs), len(remaining))
        for group_map, (a_id, b_id) in random.sample(remaining, needed):
            if random.random() < 0.5:
                chosen_pairs.append((group_map[a_id], group_map[b_id]))
            else:
                chosen_pairs.append((group_map[b_id], group_map[a_id]))

    return chosen_pairs


def _build_counts_payload(preferences: UserPreferences, browser_session_id: str) -> dict:
    excluded_qs = ExcludedPairing.objects.filter(preferences=preferences)
    excluded_total = excluded_qs.count()
    excluded_curr = excluded_qs.filter(browser_session_id=browser_session_id).count()
    excluded_teams_count = ExcludedTeam.objects.filter(preferences=preferences).count()

    matches_qs = GeneratedMatch.objects.filter(batch__preferences=preferences)
    history_total = matches_qs.count()
    history_curr = matches_qs.filter(batch__browser_session_id=browser_session_id).count()

    return {
        "excluded_total_count": excluded_total,
        "excluded_teams_count": excluded_teams_count,
        "excluded_current_session_count": excluded_curr,
        "excluded_previous_session_count": excluded_total - excluded_curr,
        "history_total_count": history_total,
        "current_session_history_count": history_curr,
        "previous_session_history_count": history_total - history_curr,
    }


@transaction.atomic
def update_preferences(
    preferences_id: int,
    exclude_previous: Optional[bool] = None,
    exclude_played_teams: Optional[bool] = None,
    gender: Optional[str] = None,
    team_type: Optional[str] = None,
    min_strength: Optional[Decimal] = None,
    max_strength: Optional[Decimal] = None,
) -> UserPreferences:
    prefs = UserPreferences.objects.select_for_update().get(pk=preferences_id)
    update_fields = ["updated_at"]
    if exclude_previous is not None:
        prefs.exclude_previous_matches = bool(exclude_previous)
        update_fields.append("exclude_previous_matches")
    if exclude_played_teams is not None:
        prefs.exclude_played_teams = bool(exclude_played_teams)
        update_fields.append("exclude_played_teams")
    if gender in {
        UserPreferences.GENDER_FILTER_MEN,
        UserPreferences.GENDER_FILTER_WOMEN,
        UserPreferences.GENDER_FILTER_MIXED,
    }:
        prefs.preferred_gender = gender
        update_fields.append("preferred_gender")
    if team_type in {
        UserPreferences.TEAM_TYPE_ALL,
        UserPreferences.TEAM_TYPE_CLUB,
        UserPreferences.TEAM_TYPE_COUNTRY,
    }:
        prefs.preferred_team_type = team_type
        update_fields.append("preferred_team_type")
    if min_strength is not None:
        prefs.preferred_min_strength = min_strength
        update_fields.append("preferred_min_strength")
    if max_strength is not None:
        prefs.preferred_max_strength = max_strength
        update_fields.append("preferred_max_strength")
    prefs.save(update_fields=update_fields)
    return prefs


@transaction.atomic
def generate_matches(
    preferences_id: int,
    browser_session_id: str,
    params: GenerationParams,
) -> GenerationResult:
    """
    Generate unique same-category match pairings within strict inclusive star-rating bounds,
    supporting unlimited history, pairing exclusions, and individual-team exclusions.
    """
    prefs = UserPreferences.objects.select_for_update().get(pk=preferences_id)

    if params.validation_error:
        counts = _build_counts_payload(prefs, browser_session_id)
        return GenerationResult(
            success=False,
            requested_count=params.count,
            error_message=params.validation_error,
            exclude_previous=params.exclude_previous,
            exclude_played_teams=params.exclude_played_teams,
            **counts,
        )

    prefs.exclude_previous_matches = params.exclude_previous
    prefs.exclude_played_teams = params.exclude_played_teams
    prefs.preferred_gender = params.gender
    prefs.preferred_team_type = params.team_type
    prefs.preferred_min_strength = params.min_strength
    prefs.preferred_max_strength = params.max_strength
    prefs.save(
        update_fields=[
            "exclude_previous_matches",
            "exclude_played_teams",
            "preferred_gender",
            "preferred_team_type",
            "preferred_min_strength",
            "preferred_max_strength",
            "updated_at",
        ]
    )

    excluded_pairs: Set[Tuple[int, int]] = set()
    if params.exclude_previous:
        excluded_pairs = set(
            ExcludedPairing.objects.filter(preferences=prefs).values_list("team_low_id", "team_high_id")
        )

    excluded_team_ids: Set[int] = set()
    if params.exclude_played_teams:
        excluded_team_ids = set(
            ExcludedTeam.objects.filter(preferences=prefs).values_list("team_id", flat=True)
        )

    locked_home: Optional[Team] = None
    selected_pairs: List[Tuple[Team, Team]] = []
    available_count = 0

    if params.locked_home_team_id is not None:
        locked_home = Team.objects.filter(id=params.locked_home_team_id, is_active=True).first()
        if locked_home is None:
            counts = _build_counts_payload(prefs, browser_session_id)
            return GenerationResult(
                success=False,
                requested_count=params.count,
                error_message="Selected home team could not be found.",
                exclude_previous=params.exclude_previous,
                exclude_played_teams=params.exclude_played_teams,
                **counts,
            )

        if params.team_type in {Team.CATEGORY_CLUB, Team.CATEGORY_COUNTRY} and params.team_type != locked_home.category:
            counts = _build_counts_payload(prefs, browser_session_id)
            return GenerationResult(
                success=False,
                requested_count=params.count,
                error_message=(
                    f"{locked_home.name} is a {locked_home.category_label} team and cannot be matched "
                    f"when Team Type is filtered to {params.team_type.title()}s."
                ),
                exclude_previous=params.exclude_previous,
                exclude_played_teams=params.exclude_played_teams,
                **counts,
            )

        if params.exclude_played_teams and locked_home.id in excluded_team_ids:
            counts = _build_counts_payload(prefs, browser_session_id)
            excl_label = (
                "Exclude Previous Pairings & Played Teams"
                if params.exclude_previous
                else "Exclude Played Teams"
            )
            return GenerationResult(
                success=False,
                requested_count=params.count,
                error_message=(
                    f"{locked_home.name} has already played and is ineligible while "
                    f"'{excl_label}' is enabled. Reset exclusions or clear the lock."
                ),
                exclude_previous=params.exclude_previous,
                exclude_played_teams=params.exclude_played_teams,
                **counts,
            )

        candidate_opponents = _build_filtered_teams(
            params, extra_filter={"category": locked_home.category}
        )
        valid_opponents = [
            opp
            for opp in candidate_opponents
            if opp.id != locked_home.id
            and canonical_pair(locked_home.id, opp.id) not in excluded_pairs
            and opp.id not in excluded_team_ids
        ]
        if params.exclude_played_teams:
            # With Exclude Played Teams enabled, the locked home team can only play once
            available_count = 1 if valid_opponents else 0
            if valid_opponents:
                selected_pairs = [(locked_home, random.choice(valid_opponents))]
        else:
            available_count = len(valid_opponents)
            if available_count > 0:
                target = min(params.count, available_count)
                chosen_opps = random.sample(valid_opponents, target)
                selected_pairs = [(locked_home, opp) for opp in chosen_opps]
    else:
        filtered_teams = _build_filtered_teams(params)
        if params.exclude_played_teams and excluded_team_ids:
            filtered_teams = [t for t in filtered_teams if t.id not in excluded_team_ids]

        clubs = [t for t in filtered_teams if t.category == Team.CATEGORY_CLUB]
        countries = [t for t in filtered_teams if t.category == Team.CATEGORY_COUNTRY]

        if params.exclude_played_teams:
            # Disjoint matching: each team can appear at most once
            selected_pairs = _sample_disjoint_category_pairs(
                clubs=clubs,
                countries=countries,
                excluded_pairs=excluded_pairs,
                target_count=params.count,
            )
            available_count = len(selected_pairs) if len(selected_pairs) < params.count else (
                (len(clubs) // 2) + (len(countries) // 2)
            )
        else:
            club_id_set = {t.id for t in clubs}
            country_id_set = {t.id for t in countries}
            excluded_club_count = sum(
                1 for (a, b) in excluded_pairs if a in club_id_set and b in club_id_set
            )
            excluded_country_count = sum(
                1 for (a, b) in excluded_pairs if a in country_id_set and b in country_id_set
            )
            available_count = (
                max(0, comb2(len(clubs)) - excluded_club_count)
                + max(0, comb2(len(countries)) - excluded_country_count)
            )
            if available_count > 0:
                selected_pairs = _sample_category_pairs(
                    clubs=clubs,
                    countries=countries,
                    excluded_pairs=excluded_pairs,
                    target_count=params.count,
                )

    if not selected_pairs:
        counts = _build_counts_payload(prefs, browser_session_id)
        rating_desc = f"{params.min_strength:.1f}–{params.max_strength:.1f}★"
        if params.exclude_played_teams and params.exclude_previous:
            msg = (
                f"No eligible matches remain in {rating_desc} with 'Exclude Previous Pairings & Played Teams' enabled. "
                "Broaden your star-rating range/filters or reset your exclusion list."
            )
        elif params.exclude_played_teams:
            msg = (
                f"No eligible matches remain in {rating_desc} with 'Exclude Played Teams' enabled. "
                "Broaden your star-rating range/filters or reset your exclusion list."
            )
        elif params.exclude_previous and ExcludedPairing.objects.filter(preferences=prefs).exists():
            msg = (
                f"No remaining unique pairings exist in {rating_desc} with 'Exclude Previous Pairings' enabled. "
                "Try broadening your filters or resetting your exclusion list."
            )
        else:
            msg = f"Not enough teams match your {rating_desc} filters. Try broadening the criteria."
        return GenerationResult(
            success=False,
            requested_count=params.count,
            generated_count=0,
            available_count=0,
            error_message=msg,
            exclude_previous=params.exclude_previous,
            exclude_played_teams=params.exclude_played_teams,
            **counts,
        )

    batch = GenerationBatch.objects.create(
        preferences=prefs,
        browser_session_id=browser_session_id,
        requested_count=params.count,
        generated_count=len(selected_pairs),
        team_type_filter=params.team_type,
        gender_filter=params.gender,
        country_filter=params.country,
        division_filter=params.division,
        min_strength=params.min_strength,
        max_strength=params.max_strength,
        exclude_enabled=params.exclude_previous,
        exclude_teams_enabled=params.exclude_played_teams,
        locked_home_team=locked_home,
    )

    match_status = (
        GeneratedMatch.STATUS_SHUFFLED
        if params.action_mode == "shuffle"
        else GeneratedMatch.STATUS_GENERATED
    )

    created_matches = []
    new_pair_exclusions = []
    new_team_exclusions = []
    existing_excl_pairs = set(
        ExcludedPairing.objects.filter(preferences=prefs).values_list("team_low_id", "team_high_id")
    )
    existing_excl_teams = set(
        ExcludedTeam.objects.filter(preferences=prefs).values_list("team_id", flat=True)
    )

    for home_team, away_team in selected_pairs:
        if home_team.category != away_team.category:
            raise ValueError("Invariant violation: attempted Club vs Country match.")
        if not (params.min_strength <= away_team.strength <= params.max_strength):
            raise ValueError("Invariant violation: away team outside requested star rating range.")
        if locked_home is None and not (params.min_strength <= home_team.strength <= params.max_strength):
            raise ValueError("Invariant violation: home team outside requested star rating range.")

        match = GeneratedMatch.objects.create(
            batch=batch,
            home_team=home_team,
            away_team=away_team,
            status=match_status,
        )
        created_matches.append(match)

        low_id, high_id = canonical_pair(home_team.id, away_team.id)
        if (low_id, high_id) not in existing_excl_pairs:
            existing_excl_pairs.add((low_id, high_id))
            new_pair_exclusions.append(
                ExcludedPairing(
                    preferences=prefs,
                    team_low_id=low_id,
                    team_high_id=high_id,
                    browser_session_id=browser_session_id,
                )
            )

        for tid in (home_team.id, away_team.id):
            if tid not in existing_excl_teams:
                existing_excl_teams.add(tid)
                new_team_exclusions.append(
                    ExcludedTeam(
                        preferences=prefs,
                        team_id=tid,
                        browser_session_id=browser_session_id,
                    )
                )

    if new_pair_exclusions:
        ExcludedPairing.objects.bulk_create(new_pair_exclusions, ignore_conflicts=True)
    if new_team_exclusions:
        ExcludedTeam.objects.bulk_create(new_team_exclusions, ignore_conflicts=True)

    partial = len(created_matches) < params.count
    info_message = ""
    if partial:
        restriction_notes = []
        if params.exclude_played_teams:
            restriction_notes.append("without repeating played teams")
        elif params.exclude_previous:
            restriction_notes.append("without repeating pairings")
        note_str = " " + " and ".join(restriction_notes) if restriction_notes else ""
        info_message = (
            f"Generated {len(created_matches)} of {params.count} requested matches — "
            f"only {len(created_matches)} valid same-category match(es) available "
            f"within {params.min_strength:.1f}–{params.max_strength:.1f}★{note_str}."
        )

    counts = _build_counts_payload(prefs, browser_session_id)
    serialized_matches = [
        {
            "id": m.id,
            "home": m.home_team.to_dict(),
            "away": m.away_team.to_dict(),
            "category": m.home_team.category,
            "category_label": f"{m.home_team.category_label} vs {m.away_team.category_label}",
            "status": m.status,
            "created_at": m.created_at.isoformat(),
        }
        for m in created_matches
    ]

    return GenerationResult(
        success=True,
        matches=serialized_matches,
        batch_code=batch.short_code,
        requested_count=params.count,
        generated_count=len(created_matches),
        available_count=available_count,
        partial=partial,
        info_message=info_message,
        exclude_previous=params.exclude_previous,
        exclude_played_teams=params.exclude_played_teams,
        **counts,
    )
