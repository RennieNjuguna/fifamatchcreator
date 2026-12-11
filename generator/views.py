import json
from datetime import timedelta
from decimal import Decimal

import pytz
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST

from generator.models import Team, UserPreferences, WeeklyFeaturedMatch
from generator.services.history import (
    clear_match_history,
    delete_match_record,
    get_history_batches,
    get_history_summary,
    reset_exclusion_list,
)
from generator.services.identity import attach_identity_cookies, resolve_visitor_context
from generator.services.match_generator import (
    generate_matches,
    get_filter_options,
    parse_strength_strict,
    sanitize_params,
    update_preferences,
)


def _sync_unified_exclusions(prefs: UserPreferences) -> UserPreferences:
    """Keep legacy pairing and played-team preference flags synchronized as one setting."""
    if prefs.exclude_previous_matches != prefs.exclude_played_teams:
        unified = bool(prefs.exclude_previous_matches or prefs.exclude_played_teams)
        prefs.exclude_previous_matches = unified
        prefs.exclude_played_teams = unified
        prefs.save(update_fields=["exclude_previous_matches", "exclude_played_teams", "updated_at"])
    return prefs


def _parse_json_body(request) -> dict:
    if request.content_type and "application/json" in request.content_type:
        try:
            data = json.loads(request.body.decode("utf-8") or "{}")
            return data if isinstance(data, dict) else {}
        except (ValueError, UnicodeDecodeError):
            return {}
    return request.POST.dict()


def _get_or_create_weekly_match() -> WeeklyFeaturedMatch:
    cet = pytz.timezone("Europe/Berlin")
    now_cet = timezone.now().astimezone(cet)
    days_since_friday = (now_cet.weekday() - 4) % 7
    last_friday = (now_cet - timedelta(days=days_since_friday)).replace(
        hour=15, minute=0, second=0, microsecond=0
    )
    if now_cet < last_friday:
        last_friday -= timedelta(days=7)
    week_key = last_friday.strftime("%Y-W%W-%m%d")

    existing = (
        WeeklyFeaturedMatch.objects.select_related("home_team", "away_team")
        .filter(week_key=week_key)
        .first()
    )
    if existing and existing.home_team.is_active and existing.away_team.is_active:
        return existing

    brighton = Team.objects.filter(slug="brighton-hove-albion-men", is_active=True).first()
    birmingham = Team.objects.filter(slug="birmingham-city-men", is_active=True).first()
    if brighton and birmingham and not WeeklyFeaturedMatch.objects.exists():
        return WeeklyFeaturedMatch.objects.create(
            week_key=week_key, home_team=brighton, away_team=birmingham
        )

    clubs = list(
        Team.objects.filter(
            is_active=True, category=Team.CATEGORY_CLUB, strength__gte=Decimal("4.0")
        ).order_by("id")
    )
    if len(clubs) < 2:
        clubs = list(Team.objects.filter(is_active=True, category=Team.CATEGORY_CLUB).order_by("id"))

    idx = abs(hash(week_key)) % len(clubs)
    opp_idx = (idx + max(1, len(clubs) // 3)) % len(clubs)
    if opp_idx == idx:
        opp_idx = (idx + 1) % len(clubs)

    if existing:
        existing.home_team = clubs[idx]
        existing.away_team = clubs[opp_idx]
        existing.save()
        return existing
    return WeeklyFeaturedMatch.objects.create(
        week_key=week_key, home_team=clubs[idx], away_team=clubs[opp_idx]
    )


def _next_friday_15_cet_iso() -> str:
    cet = pytz.timezone("Europe/Berlin")
    now_cet = timezone.now().astimezone(cet)
    days_until_friday = (4 - now_cet.weekday()) % 7
    target = (now_cet + timedelta(days=days_until_friday)).replace(
        hour=15, minute=0, second=0, microsecond=0
    )
    if now_cet >= target:
        target += timedelta(days=7)
    return target.astimezone(pytz.UTC).isoformat()


@ensure_csrf_cookie
@require_GET
def match_generator_view(request):
    ctx = resolve_visitor_context(request)
    prefs = _sync_unified_exclusions(ctx.preferences)

    locked_team = None
    raw_team_id = request.GET.get("team")
    if raw_team_id:
        try:
            locked_team = Team.objects.filter(id=int(raw_team_id), is_active=True).first()
        except (ValueError, TypeError):
            locked_team = None

    initial_gender = prefs.preferred_gender
    initial_team_type = prefs.preferred_team_type
    if locked_team:
        initial_gender = locked_team.gender
        initial_team_type = locked_team.category

    filter_options = get_filter_options(gender=initial_gender, team_type=initial_team_type)
    summary = get_history_summary(prefs, ctx.browser_session_id)

    context = {
        "active_nav": "generator",
        "preferences": prefs,
        "initial_gender": initial_gender,
        "initial_team_type": initial_team_type,
        "filter_options": filter_options,
        "locked_team": locked_team,
        "history_summary": summary,
        "total_teams_count": Team.objects.filter(is_active=True).count(),
    }
    response = render(request, "generator/match_generator.html", context)
    return attach_identity_cookies(response, ctx)


@ensure_csrf_cookie
@require_GET
def match_of_the_week_view(request):
    ctx = resolve_visitor_context(request)
    featured = _get_or_create_weekly_match()
    summary = get_history_summary(ctx.preferences, ctx.browser_session_id)
    context = {
        "active_nav": "motw",
        "featured": featured,
        "next_match_iso": _next_friday_15_cet_iso(),
        "history_summary": summary,
    }
    response = render(request, "generator/match_of_the_week.html", context)
    return attach_identity_cookies(response, ctx)


@ensure_csrf_cookie
@require_GET
def teams_list_view(request):
    ctx = resolve_visitor_context(request)
    all_teams = Team.objects.filter(is_active=True).order_by(
        "gender", "country", "division", "name"
    )

    grouped = {"men": {}, "women": {}}
    total_count = 0
    for team in all_teams:
        total_count += 1
        gender_bucket = grouped[team.gender]
        country_bucket = gender_bucket.setdefault(team.country, {})
        division_list = country_bucket.setdefault(team.division, [])
        division_list.append(team)

    sections = []
    for gender_key, label in (("men", "Men"), ("women", "Women")):
        countries_list = []
        for country_name in sorted(grouped[gender_key].keys()):
            divisions_list = []
            for div_name in sorted(grouped[gender_key][country_name].keys()):
                divisions_list.append(
                    {
                        "name": div_name,
                        "teams": grouped[gender_key][country_name][div_name],
                    }
                )
            countries_list.append(
                {
                    "name": country_name,
                    "category": (
                        "country"
                        if country_name in ("International Men", "International Women")
                        else "club"
                    ),
                    "divisions": divisions_list,
                }
            )
        sections.append({"key": gender_key, "label": label, "countries": countries_list})

    summary = get_history_summary(ctx.preferences, ctx.browser_session_id)
    context = {
        "active_nav": "teams",
        "sections": sections,
        "total_teams_count": total_count,
        "history_summary": summary,
    }
    response = render(request, "generator/teams.html", context)
    return attach_identity_cookies(response, ctx)


@ensure_csrf_cookie
@require_GET
def team_detail_view(request, slug: str):
    ctx = resolve_visitor_context(request)
    team = get_object_or_404(Team, slug=slug, is_active=True)
    other_teams = (
        Team.objects.filter(
            is_active=True,
            gender=team.gender,
            country=team.country,
            division=team.division,
        )
        .exclude(id=team.id)
        .order_by("name")
    )
    summary = get_history_summary(ctx.preferences, ctx.browser_session_id)
    context = {
        "active_nav": "teams",
        "team": team,
        "other_teams": other_teams,
        "history_summary": summary,
    }
    response = render(request, "generator/team_detail.html", context)
    return attach_identity_cookies(response, ctx)


@ensure_csrf_cookie
@require_GET
def match_history_view(request):
    ctx = resolve_visitor_context(request)
    _sync_unified_exclusions(ctx.preferences)
    session_scope = request.GET.get("scope", "all")
    if session_scope not in {"all", "current", "previous"}:
        session_scope = "all"
    category_filter = request.GET.get("category", "all")
    if category_filter not in {"all", Team.CATEGORY_CLUB, Team.CATEGORY_COUNTRY}:
        category_filter = "all"

    summary = get_history_summary(ctx.preferences, ctx.browser_session_id)
    batches = get_history_batches(
        ctx.preferences,
        ctx.browser_session_id,
        session_scope=session_scope,
        category_filter=category_filter,
    )
    context = {
        "active_nav": "history",
        "preferences": ctx.preferences,
        "summary": summary,
        "history_summary": summary,
        "batches": batches,
        "session_scope": session_scope,
        "category_filter": category_filter,
    }
    response = render(request, "generator/match_history.html", context)
    return attach_identity_cookies(response, ctx)


@require_GET
def legal_view(request, page: str):
    ctx = resolve_visitor_context(request)
    titles = {
        "terms": "Terms and Conditions",
        "privacy": "Privacy Policy",
        "cookies": "Cookie Policy",
    }
    summary = get_history_summary(ctx.preferences, ctx.browser_session_id)
    context = {
        "active_nav": "",
        "page_key": page,
        "page_title": titles.get(page, "Policy"),
        "history_summary": summary,
    }
    response = render(request, "generator/legal.html", context)
    return attach_identity_cookies(response, ctx)


@require_GET
def api_filters_view(request):
    ctx = resolve_visitor_context(request)
    gender = request.GET.get("gender", UserPreferences.GENDER_FILTER_MEN).lower()
    team_type = request.GET.get("team_type", UserPreferences.TEAM_TYPE_ALL).lower()
    country = request.GET.get("country", "").strip()
    options = get_filter_options(gender=gender, team_type=team_type, country=country)
    response = JsonResponse(options)
    return attach_identity_cookies(response, ctx)


@require_POST
def api_generate_view(request):
    ctx = resolve_visitor_context(request)
    prefs = _sync_unified_exclusions(ctx.preferences)
    raw = _parse_json_body(request)
    params = sanitize_params(
        raw,
        fallback_exclude=prefs.exclude_previous_matches,
        fallback_exclude_teams=prefs.exclude_played_teams,
    )
    if params.exclude_previous or params.exclude_played_teams:
        params.exclude_previous = True
        params.exclude_played_teams = True
    result = generate_matches(
        preferences_id=prefs.id,
        browser_session_id=ctx.browser_session_id,
        params=params,
    )
    payload = {
        "success": result.success,
        "matches": result.matches,
        "batch_code": result.batch_code,
        "requested_count": result.requested_count,
        "generated_count": result.generated_count,
        "available_count": result.available_count,
        "partial": result.partial,
        "error_message": result.error_message,
        "info_message": result.info_message,
        "exclude_previous": result.exclude_previous,
        "exclude_played_teams": result.exclude_played_teams,
        "excluded_total_count": result.excluded_total_count,
        "excluded_teams_count": result.excluded_teams_count,
        "excluded_current_session_count": result.excluded_current_session_count,
        "excluded_previous_session_count": result.excluded_previous_session_count,
        "history_total_count": result.history_total_count,
        "current_session_history_count": result.current_session_history_count,
        "previous_session_history_count": result.previous_session_history_count,
    }
    response = JsonResponse(payload, status=200)
    return attach_identity_cookies(response, ctx)


@require_POST
def api_preferences_view(request):
    ctx = resolve_visitor_context(request)
    raw = _parse_json_body(request)

    def _opt_bool(key):
        if key not in raw:
            return None
        val = raw.get(key)
        if isinstance(val, str):
            return val.lower().strip() in {"1", "true", "yes", "on"}
        return bool(val)

    exclude_prev = _opt_bool("exclude_previous")
    exclude_teams = _opt_bool("exclude_played_teams")
    if exclude_prev is not None or exclude_teams is not None:
        unified = bool(exclude_prev) or bool(exclude_teams)
        exclude_prev = unified
        exclude_teams = unified

    min_s = parse_strength_strict(raw["min_strength"]) if "min_strength" in raw else None
    max_s = parse_strength_strict(raw["max_strength"]) if "max_strength" in raw else None
    if min_s is not None and max_s is not None and min_s > max_s:
        summary = get_history_summary(ctx.preferences, ctx.browser_session_id)
        response = JsonResponse(
            {
                "success": False,
                "error_message": "Minimum star rating cannot exceed maximum star rating.",
                **summary,
            },
            status=400,
        )
        return attach_identity_cookies(response, ctx)

    prefs = update_preferences(
        preferences_id=ctx.preferences.id,
        exclude_previous=exclude_prev,
        exclude_played_teams=exclude_teams,
        gender=raw.get("gender"),
        team_type=raw.get("team_type"),
        min_strength=min_s,
        max_strength=max_s,
    )
    summary = get_history_summary(prefs, ctx.browser_session_id)
    response = JsonResponse({"success": True, **summary})
    return attach_identity_cookies(response, ctx)


@require_POST
def api_delete_match_view(request, match_id: int):
    ctx = resolve_visitor_context(request)
    deleted = delete_match_record(ctx.preferences, match_id)
    summary = get_history_summary(ctx.preferences, ctx.browser_session_id)
    response = JsonResponse({"success": deleted, **summary})
    return attach_identity_cookies(response, ctx)


@require_POST
def api_clear_history_view(request):
    ctx = resolve_visitor_context(request)
    deleted_count = clear_match_history(ctx.preferences)
    summary = get_history_summary(ctx.preferences, ctx.browser_session_id)
    response = JsonResponse({"success": True, "deleted_count": deleted_count, **summary})
    return attach_identity_cookies(response, ctx)


@require_POST
def api_reset_exclusions_view(request):
    ctx = resolve_visitor_context(request)
    raw = _parse_json_body(request)
    scope = str(raw.get("scope", "all")).lower().strip()
    if scope not in {"all", "pairings", "teams"}:
        scope = "all"
    deleted_count = reset_exclusion_list(ctx.preferences, scope=scope)
    summary = get_history_summary(ctx.preferences, ctx.browser_session_id)
    response = JsonResponse({"success": True, "deleted_count": deleted_count, **summary})
    return attach_identity_cookies(response, ctx)
