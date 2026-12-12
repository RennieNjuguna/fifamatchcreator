import json
import re
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db.models import Count, Q
from django.http import Http404, HttpResponse, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST

from generator.models import Fixture, League, Team, UserPreferences
from generator.services.history import get_history_summary
from generator.services.identity import attach_identity_cookies, resolve_visitor_context
from generator.services.league import (
    LeagueServiceError,
    add_manual_participant,
    archive_league,
    can_manage_league,
    confirm_league_teams,
    create_league,
    delete_fixture_result,
    delete_league,
    generate_league_fixtures,
    get_eligible_teams_for_league,
    get_league_dashboard_data,
    parse_league_config,
    record_fixture_result,
    remove_manual_participant,
    reorder_round_fixtures,
    replace_participant_randomly,
    select_random_teams_for_league,
    serialize_participants,
    set_manual_teams_for_league,
    toggle_participant_lock,
    unarchive_league,
    unlock_league_teams,
    update_fixture_schedule,
    update_league_config,
)
from generator.services.league_export import export_league_pdf, export_league_xlsx
from generator.services.match_generator import (
    _parse_bool,
    filter_eligible_teams,
    get_filter_options,
    parse_strength_strict,
)
from generator.views import _parse_json_body


def _safe_filename(name: str, ext: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9_-]+", "_", (name or "league").strip()).strip("_") or "league"
    return f"{slug[:60]}.{ext}"


def _json_error(message: str, status: int = 400) -> JsonResponse:
    return JsonResponse({"success": False, "error_message": message}, status=status)


def _league_or_404(league_id: int) -> League:
    return get_object_or_404(League, pk=league_id)


def _authorize_league_mutation(request, ctx, league: League):
    if not can_manage_league(request, ctx, league):
        return _json_error(
            "You are not authorized to modify this league.", status=403
        )
    return None


@ensure_csrf_cookie
@require_GET
def leagues_list_view(request):
    ctx = resolve_visitor_context(request)
    status_filter = request.GET.get("status", "all").lower().strip()
    valid_statuses = {
        "all",
        League.STATUS_DRAFT,
        League.STATUS_CONFIRMED,
        League.STATUS_ACTIVE,
        League.STATUS_COMPLETED,
        League.STATUS_ARCHIVED,
    }
    if status_filter not in valid_statuses:
        status_filter = "all"

    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated and (user.is_staff or user.is_superuser):
        qs = League.objects.all()
    else:
        owner_q = Q(owner=ctx.preferences)
        if user is not None and user.is_authenticated:
            owner_q |= Q(owner_user=user)
        qs = League.objects.filter(owner_q)

    qs = qs.annotate(
        participant_count=Count("participants", distinct=True),
        total_fixtures=Count("fixtures", distinct=True),
        completed_fixtures=Count(
            "fixtures",
            filter=Q(fixtures__status=Fixture.STATUS_COMPLETED),
            distinct=True,
        ),
        cancelled_fixtures=Count(
            "fixtures",
            filter=Q(fixtures__status=Fixture.STATUS_CANCELLED),
            distinct=True,
        ),
    ).order_by("-created_at")

    all_leagues = list(qs)
    counts = {
        "all": len(all_leagues),
        League.STATUS_DRAFT: 0,
        League.STATUS_CONFIRMED: 0,
        League.STATUS_ACTIVE: 0,
        League.STATUS_COMPLETED: 0,
        League.STATUS_ARCHIVED: 0,
    }
    leagues_cards = []
    for lg in all_leagues:
        counts[lg.status] = counts.get(lg.status, 0) + 1
        if status_filter != "all" and lg.status != status_filter:
            continue
        playable = lg.total_fixtures - lg.cancelled_fixtures
        pct = round((lg.completed_fixtures / playable) * 100.0, 1) if playable > 0 else 0.0
        leagues_cards.append(
            {
                "league": lg,
                "participant_count": lg.participant_count,
                "total_fixtures": lg.total_fixtures,
                "completed_fixtures": lg.completed_fixtures,
                "completion_percentage": pct,
                "can_manage": can_manage_league(request, ctx, lg),
            }
        )

    summary = get_history_summary(ctx.preferences, ctx.browser_session_id)
    context = {
        "active_nav": "leagues",
        "active_league_subnav": "all",
        "history_summary": summary,
        "leagues": leagues_cards,
        "status_filter": status_filter,
        "status_counts": counts,
    }
    response = render(request, "generator/leagues_list.html", context)
    return attach_identity_cookies(response, ctx)


@ensure_csrf_cookie
@require_GET
def league_create_view(request):
    ctx = resolve_visitor_context(request)
    initial_gender = UserPreferences.GENDER_FILTER_MEN
    initial_team_type = Team.CATEGORY_CLUB
    filter_options = get_filter_options(
        gender=initial_gender, team_type=initial_team_type
    )
    initial_eligible_count = len(
        filter_eligible_teams(
            gender=initial_gender,
            team_type=initial_team_type,
            min_strength=Decimal("0.5"),
            max_strength=Decimal("5.0"),
        )
    )

    summary = get_history_summary(ctx.preferences, ctx.browser_session_id)
    context = {
        "active_nav": "leagues",
        "active_league_subnav": "create",
        "history_summary": summary,
        "filter_options": filter_options,
        "initial_gender": initial_gender,
        "initial_team_type": initial_team_type,
        "initial_eligible_count": initial_eligible_count,
        "tie_breaker_choices": League.TIE_BREAKER_CHOICES,
    }
    response = render(request, "generator/league_create.html", context)
    return attach_identity_cookies(response, ctx)


@ensure_csrf_cookie
@require_GET
def league_setup_view(request, league_id: int):
    ctx = resolve_visitor_context(request)
    league = _league_or_404(league_id)

    if not can_manage_league(request, ctx, league):
        if league.is_public and league.fixtures_generated:
            return redirect("league_dashboard", league_id=league.id)
        return HttpResponseForbidden("You are not authorized to configure this league.")

    if league.fixtures_generated:
        return redirect("league_dashboard", league_id=league.id)

    participants = serialize_participants(league)
    eligible = get_eligible_teams_for_league(league)
    filter_options = get_filter_options(
        gender=league.gender,
        team_type=league.team_type,
        country=league.country_filter,
    )
    summary = get_history_summary(ctx.preferences, ctx.browser_session_id)

    context = {
        "active_nav": "leagues",
        "active_league_subnav": "create",
        "history_summary": summary,
        "league": league,
        "participants": participants,
        "participants_json": json.dumps(participants),
        "eligible_count": len(eligible),
        "filter_options": filter_options,
        "tie_breaker_choices": League.TIE_BREAKER_CHOICES,
    }
    response = render(request, "generator/league_setup.html", context)
    return attach_identity_cookies(response, ctx)


@ensure_csrf_cookie
@require_GET
def league_dashboard_view(request, league_id: int):
    ctx = resolve_visitor_context(request)
    league = _league_or_404(league_id)
    can_manage = can_manage_league(request, ctx, league)

    if not can_manage and not league.is_public:
        return HttpResponseForbidden("This league is private.")

    if not league.fixtures_generated and can_manage:
        return redirect("league_setup", league_id=league.id)

    raw_team_id = request.GET.get("team")
    selected_team_id = None
    if raw_team_id:
        try:
            selected_team_id = int(raw_team_id)
        except (TypeError, ValueError):
            selected_team_id = None

    dashboard = get_league_dashboard_data(league, selected_team_id=selected_team_id)
    summary = get_history_summary(ctx.preferences, ctx.browser_session_id)
    share_url = request.build_absolute_uri(
        reverse("league_share", kwargs={"share_token": str(league.share_token)})
    )

    context = {
        "active_nav": "leagues",
        "active_league_subnav": "all",
        "history_summary": summary,
        "league": league,
        "dashboard": dashboard,
        "dashboard_json": json.dumps(dashboard),
        "can_manage": can_manage,
        "is_shared_view": False,
        "share_url": share_url,
        "export_excel_url": reverse("league_export_excel", kwargs={"league_id": league.id}),
        "export_pdf_url": reverse("league_export_pdf", kwargs={"league_id": league.id}),
    }
    response = render(request, "generator/league_dashboard.html", context)
    return attach_identity_cookies(response, ctx)


@ensure_csrf_cookie
@require_GET
def league_share_view(request, share_token):
    ctx = resolve_visitor_context(request)
    league = get_object_or_404(League, share_token=share_token)
    if not league.is_public:
        raise Http404("Public league page is not available.")

    raw_team_id = request.GET.get("team")
    selected_team_id = None
    if raw_team_id:
        try:
            selected_team_id = int(raw_team_id)
        except (TypeError, ValueError):
            selected_team_id = None

    dashboard = get_league_dashboard_data(league, selected_team_id=selected_team_id)
    summary = get_history_summary(ctx.preferences, ctx.browser_session_id)
    share_url = request.build_absolute_uri()

    context = {
        "active_nav": "leagues",
        "active_league_subnav": "",
        "history_summary": summary,
        "league": league,
        "dashboard": dashboard,
        "dashboard_json": json.dumps(dashboard),
        "can_manage": False,
        "is_shared_view": True,
        "share_url": share_url,
        "export_excel_url": reverse("league_share_export_excel", kwargs={"share_token": str(league.share_token)}),
        "export_pdf_url": reverse("league_share_export_pdf", kwargs={"share_token": str(league.share_token)}),
    }
    response = render(request, "generator/league_dashboard.html", context)
    return attach_identity_cookies(response, ctx)


@require_GET
def league_export_excel_view(request, league_id: int):
    ctx = resolve_visitor_context(request)
    league = _league_or_404(league_id)
    if not can_manage_league(request, ctx, league) and not league.is_public:
        return HttpResponseForbidden("You are not authorized to export this league.")
    content = export_league_xlsx(league)
    resp = HttpResponse(
        content,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    resp["Content-Disposition"] = f'attachment; filename="{_safe_filename(league.name, "xlsx")}"'
    return attach_identity_cookies(resp, ctx)


@require_GET
def league_export_pdf_view(request, league_id: int):
    ctx = resolve_visitor_context(request)
    league = _league_or_404(league_id)
    if not can_manage_league(request, ctx, league) and not league.is_public:
        return HttpResponseForbidden("You are not authorized to export this league.")
    content = export_league_pdf(league)
    resp = HttpResponse(content, content_type="application/pdf")
    resp["Content-Disposition"] = f'attachment; filename="{_safe_filename(league.name, "pdf")}"'
    return attach_identity_cookies(resp, ctx)


@require_GET
def league_share_export_excel_view(request, share_token):
    ctx = resolve_visitor_context(request)
    league = get_object_or_404(League, share_token=share_token, is_public=True)
    content = export_league_xlsx(league)
    resp = HttpResponse(
        content,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    resp["Content-Disposition"] = f'attachment; filename="{_safe_filename(league.name, "xlsx")}"'
    return attach_identity_cookies(resp, ctx)


@require_GET
def league_share_export_pdf_view(request, share_token):
    ctx = resolve_visitor_context(request)
    league = get_object_or_404(League, share_token=share_token, is_public=True)
    content = export_league_pdf(league)
    resp = HttpResponse(content, content_type="application/pdf")
    resp["Content-Disposition"] = f'attachment; filename="{_safe_filename(league.name, "pdf")}"'
    return attach_identity_cookies(resp, ctx)


# ---------------------------------------------------------------------------
# JSON API Endpoints
# ---------------------------------------------------------------------------

@require_GET
def api_eligible_teams_view(request):
    ctx = resolve_visitor_context(request)
    gender = str(request.GET.get("gender", UserPreferences.GENDER_FILTER_MEN) or "").lower().strip()
    if gender not in {
        UserPreferences.GENDER_FILTER_MEN,
        UserPreferences.GENDER_FILTER_WOMEN,
        UserPreferences.GENDER_FILTER_MIXED,
    }:
        gender = UserPreferences.GENDER_FILTER_MEN

    team_type = str(request.GET.get("team_type", Team.CATEGORY_CLUB) or "").lower().strip()
    if team_type not in {Team.CATEGORY_CLUB, Team.CATEGORY_COUNTRY}:
        team_type = Team.CATEGORY_CLUB

    min_s = parse_strength_strict(request.GET.get("min_strength", "0.5")) or Decimal("0.5")
    max_s = parse_strength_strict(request.GET.get("max_strength", "5.0")) or Decimal("5.0")
    if min_s > max_s:
        min_s, max_s = max_s, min_s

    country = (request.GET.get("country") or "").strip()
    division = (request.GET.get("division") or "").strip() if country else ""
    query = (request.GET.get("q") or "").strip()

    try:
        limit = int(request.GET.get("limit", 80))
    except (TypeError, ValueError):
        limit = 80
    limit = max(1, min(300, limit))

    teams = filter_eligible_teams(
        gender=gender,
        team_type=team_type,
        min_strength=min_s,
        max_strength=max_s,
        country=country,
        division=division,
        search_query=query,
    )

    resp = JsonResponse(
        {
            "success": True,
            "total_count": len(teams),
            "teams": [t.to_dict() for t in teams[:limit]],
        }
    )
    return attach_identity_cookies(resp, ctx)


@require_POST
def api_league_create_view(request):
    ctx = resolve_visitor_context(request)
    raw = _parse_json_body(request)
    try:
        cfg = parse_league_config(raw)
        user = getattr(request, "user", None)
        owner_user = user if (user is not None and user.is_authenticated) else None
        league = create_league(cfg, owner=ctx.preferences, owner_user=owner_user)
    except (LeagueServiceError, ValidationError) as exc:
        msg = exc.message if hasattr(exc, "message") else str(exc)
        resp = _json_error(msg, status=400)
        return attach_identity_cookies(resp, ctx)

    resp = JsonResponse(
        {
            "success": True,
            "league_id": league.id,
            "redirect_url": reverse("league_setup", kwargs={"league_id": league.id}),
        }
    )
    return attach_identity_cookies(resp, ctx)


@require_POST
def api_league_update_config_view(request, league_id: int):
    ctx = resolve_visitor_context(request)
    league = _league_or_404(league_id)
    denied = _authorize_league_mutation(request, ctx, league)
    if denied:
        return attach_identity_cookies(denied, ctx)

    raw = _parse_json_body(request)
    try:
        cfg = parse_league_config(raw)
        updated = update_league_config(league.id, cfg)
    except (LeagueServiceError, ValidationError) as exc:
        msg = exc.message if hasattr(exc, "message") else str(exc)
        return attach_identity_cookies(_json_error(msg, status=400), ctx)

    participants = serialize_participants(updated)
    eligible = get_eligible_teams_for_league(updated)
    resp = JsonResponse(
        {
            "success": True,
            "league": {
                "id": updated.id,
                "name": updated.name,
                "format": updated.format,
                "format_label": updated.format_label,
                "number_of_teams": updated.number_of_teams,
                "gender": updated.gender,
                "gender_label": updated.gender_label,
                "team_type": updated.team_type,
                "team_type_label": updated.team_type_label,
                "min_strength": f"{updated.min_strength:.1f}",
                "max_strength": f"{updated.max_strength:.1f}",
                "country_filter": updated.country_filter,
                "division_filter": updated.division_filter,
                "teams_confirmed": updated.teams_confirmed,
                "status": updated.status,
            },
            "participants": participants,
            "eligible_count": len(eligible),
        }
    )
    return attach_identity_cookies(resp, ctx)


@require_GET
def api_league_eligible_teams_view(request, league_id: int):
    ctx = resolve_visitor_context(request)
    league = _league_or_404(league_id)
    if not can_manage_league(request, ctx, league):
        return attach_identity_cookies(
            _json_error("You are not authorized to access this league.", status=403), ctx
        )

    query = (request.GET.get("q") or "").strip()
    ignore_opt = _parse_bool(request.GET.get("all_eligible"), False)
    country = request.GET.get("country")
    division = request.GET.get("division")
    raw_min = request.GET.get("min_strength")
    raw_max = request.GET.get("max_strength")
    min_s = parse_strength_strict(raw_min) if raw_min else None
    max_s = parse_strength_strict(raw_max) if raw_max else None

    teams = get_eligible_teams_for_league(
        league,
        search_query=query,
        ignore_optional_filters=ignore_opt,
        country_override=country if country is not None else None,
        division_override=division if division is not None else None,
        min_strength_override=min_s,
        max_strength_override=max_s,
    )
    selected_ids = set(league.participants.values_list("team_id", flat=True))
    try:
        limit = int(request.GET.get("limit", 80))
    except (TypeError, ValueError):
        limit = 80
    limit = max(1, min(300, limit))

    serialized = []
    for t in teams[:limit]:
        d = t.to_dict()
        d["is_selected"] = t.id in selected_ids
        serialized.append(d)

    resp = JsonResponse(
        {
            "success": True,
            "total_count": len(teams),
            "teams": serialized,
        }
    )
    return attach_identity_cookies(resp, ctx)


def _participants_response(ctx, league: League, participants: list):
    league.refresh_from_db()
    resp = JsonResponse(
        {
            "success": True,
            "participants": participants,
            "selected_count": len(participants),
            "target_count": league.number_of_teams,
            "teams_confirmed": league.teams_confirmed,
            "fixtures_generated": league.fixtures_generated,
            "status": league.status,
            "status_label": league.status_label,
        }
    )
    return attach_identity_cookies(resp, ctx)


@require_POST
def api_league_select_random_view(request, league_id: int):
    ctx = resolve_visitor_context(request)
    league = _league_or_404(league_id)
    denied = _authorize_league_mutation(request, ctx, league)
    if denied:
        return attach_identity_cookies(denied, ctx)

    try:
        participants = select_random_teams_for_league(league.id)
    except (LeagueServiceError, ValidationError) as exc:
        return attach_identity_cookies(_json_error(str(exc), status=400), ctx)
    return _participants_response(ctx, league, participants)


@require_POST
def api_league_replace_team_view(request, league_id: int):
    ctx = resolve_visitor_context(request)
    league = _league_or_404(league_id)
    denied = _authorize_league_mutation(request, ctx, league)
    if denied:
        return attach_identity_cookies(denied, ctx)

    raw = _parse_json_body(request)
    try:
        team_id = int(raw.get("team_id"))
        participants = replace_participant_randomly(league.id, team_id)
    except (TypeError, ValueError):
        return attach_identity_cookies(_json_error("Valid team_id is required.", status=400), ctx)
    except (LeagueServiceError, ValidationError) as exc:
        return attach_identity_cookies(_json_error(str(exc), status=400), ctx)
    return _participants_response(ctx, league, participants)


@require_POST
def api_league_toggle_lock_view(request, league_id: int):
    ctx = resolve_visitor_context(request)
    league = _league_or_404(league_id)
    denied = _authorize_league_mutation(request, ctx, league)
    if denied:
        return attach_identity_cookies(denied, ctx)

    raw = _parse_json_body(request)
    try:
        team_id = int(raw.get("team_id"))
        locked = raw.get("is_locked")
        if isinstance(locked, str):
            locked = _parse_bool(locked, True)
        participants = toggle_participant_lock(league.id, team_id, locked=locked)
    except (TypeError, ValueError):
        return attach_identity_cookies(_json_error("Valid team_id is required.", status=400), ctx)
    except (LeagueServiceError, ValidationError) as exc:
        return attach_identity_cookies(_json_error(str(exc), status=400), ctx)
    return _participants_response(ctx, league, participants)


@require_POST
def api_league_add_team_view(request, league_id: int):
    ctx = resolve_visitor_context(request)
    league = _league_or_404(league_id)
    denied = _authorize_league_mutation(request, ctx, league)
    if denied:
        return attach_identity_cookies(denied, ctx)

    raw = _parse_json_body(request)
    try:
        team_id = int(raw.get("team_id"))
        participants = add_manual_participant(league.id, team_id)
    except (TypeError, ValueError):
        return attach_identity_cookies(_json_error("Valid team_id is required.", status=400), ctx)
    except (LeagueServiceError, ValidationError) as exc:
        return attach_identity_cookies(_json_error(str(exc), status=400), ctx)
    return _participants_response(ctx, league, participants)


@require_POST
def api_league_remove_team_view(request, league_id: int):
    ctx = resolve_visitor_context(request)
    league = _league_or_404(league_id)
    denied = _authorize_league_mutation(request, ctx, league)
    if denied:
        return attach_identity_cookies(denied, ctx)

    raw = _parse_json_body(request)
    try:
        team_id = int(raw.get("team_id"))
        participants = remove_manual_participant(league.id, team_id)
    except (TypeError, ValueError):
        return attach_identity_cookies(_json_error("Valid team_id is required.", status=400), ctx)
    except (LeagueServiceError, ValidationError) as exc:
        return attach_identity_cookies(_json_error(str(exc), status=400), ctx)
    return _participants_response(ctx, league, participants)


@require_POST
def api_league_set_teams_view(request, league_id: int):
    ctx = resolve_visitor_context(request)
    league = _league_or_404(league_id)
    denied = _authorize_league_mutation(request, ctx, league)
    if denied:
        return attach_identity_cookies(denied, ctx)

    raw = _parse_json_body(request)
    team_ids = raw.get("team_ids")
    if not isinstance(team_ids, list):
        return attach_identity_cookies(_json_error("team_ids list is required.", status=400), ctx)
    try:
        participants = set_manual_teams_for_league(
            league.id, team_ids, lock_all=_parse_bool(raw.get("lock_all"), False)
        )
    except (LeagueServiceError, ValidationError) as exc:
        return attach_identity_cookies(_json_error(str(exc), status=400), ctx)
    return _participants_response(ctx, league, participants)


@require_POST
def api_league_confirm_teams_view(request, league_id: int):
    ctx = resolve_visitor_context(request)
    league = _league_or_404(league_id)
    denied = _authorize_league_mutation(request, ctx, league)
    if denied:
        return attach_identity_cookies(denied, ctx)

    try:
        updated = confirm_league_teams(league.id)
    except (LeagueServiceError, ValidationError) as exc:
        return attach_identity_cookies(_json_error(str(exc), status=400), ctx)
    return _participants_response(ctx, updated, serialize_participants(updated))


@require_POST
def api_league_unlock_teams_view(request, league_id: int):
    ctx = resolve_visitor_context(request)
    league = _league_or_404(league_id)
    denied = _authorize_league_mutation(request, ctx, league)
    if denied:
        return attach_identity_cookies(denied, ctx)

    try:
        updated = unlock_league_teams(league.id)
    except (LeagueServiceError, ValidationError) as exc:
        return attach_identity_cookies(_json_error(str(exc), status=400), ctx)
    return _participants_response(ctx, updated, serialize_participants(updated))


@require_POST
def api_league_generate_fixtures_view(request, league_id: int):
    ctx = resolve_visitor_context(request)
    league = _league_or_404(league_id)
    denied = _authorize_league_mutation(request, ctx, league)
    if denied:
        return attach_identity_cookies(denied, ctx)

    try:
        fixtures = generate_league_fixtures(league.id)
    except (LeagueServiceError, ValidationError) as exc:
        return attach_identity_cookies(_json_error(str(exc), status=400), ctx)

    resp = JsonResponse(
        {
            "success": True,
            "fixture_count": len(fixtures),
            "redirect_url": reverse("league_dashboard", kwargs={"league_id": league.id}),
        }
    )
    return attach_identity_cookies(resp, ctx)


def _dashboard_json_response(ctx, league: League, selected_team_id=None, extra: dict = None):
    league.refresh_from_db()
    dashboard = get_league_dashboard_data(league, selected_team_id=selected_team_id)
    payload = {"success": True, "dashboard": dashboard}
    if extra:
        payload.update(extra)
    resp = JsonResponse(payload)
    return attach_identity_cookies(resp, ctx)


@require_POST
def api_fixture_result_view(request, league_id: int, fixture_id: int):
    ctx = resolve_visitor_context(request)
    league = _league_or_404(league_id)
    denied = _authorize_league_mutation(request, ctx, league)
    if denied:
        return attach_identity_cookies(denied, ctx)

    raw = _parse_json_body(request)
    has_match_date = "match_date" in raw
    try:
        fx = record_fixture_result(
            league.id,
            fixture_id,
            raw.get("home_score"),
            raw.get("away_score"),
            match_date=raw.get("match_date"),
            update_match_date=has_match_date,
        )
    except (LeagueServiceError, ValidationError) as exc:
        return attach_identity_cookies(_json_error(str(exc), status=400), ctx)

    return _dashboard_json_response(
        ctx,
        league,
        selected_team_id=raw.get("selected_team_id"),
        extra={"fixture": fx.to_dict()},
    )


@require_POST
def api_fixture_delete_result_view(request, league_id: int, fixture_id: int):
    ctx = resolve_visitor_context(request)
    league = _league_or_404(league_id)
    denied = _authorize_league_mutation(request, ctx, league)
    if denied:
        return attach_identity_cookies(denied, ctx)

    raw = _parse_json_body(request)
    try:
        fx = delete_fixture_result(league.id, fixture_id)
    except (LeagueServiceError, ValidationError) as exc:
        return attach_identity_cookies(_json_error(str(exc), status=400), ctx)

    return _dashboard_json_response(
        ctx,
        league,
        selected_team_id=raw.get("selected_team_id"),
        extra={"fixture": fx.to_dict()},
    )


@require_POST
def api_fixture_schedule_view(request, league_id: int, fixture_id: int):
    ctx = resolve_visitor_context(request)
    league = _league_or_404(league_id)
    denied = _authorize_league_mutation(request, ctx, league)
    if denied:
        return attach_identity_cookies(denied, ctx)

    raw = _parse_json_body(request)
    try:
        fx = update_fixture_schedule(
            league.id,
            fixture_id,
            status=raw.get("status"),
            match_date=raw.get("match_date"),
            update_match_date=("match_date" in raw),
        )
    except (LeagueServiceError, ValidationError) as exc:
        return attach_identity_cookies(_json_error(str(exc), status=400), ctx)

    return _dashboard_json_response(
        ctx,
        league,
        selected_team_id=raw.get("selected_team_id"),
        extra={"fixture": fx.to_dict()},
    )


@require_POST
def api_fixtures_reorder_view(request, league_id: int):
    ctx = resolve_visitor_context(request)
    league = _league_or_404(league_id)
    denied = _authorize_league_mutation(request, ctx, league)
    if denied:
        return attach_identity_cookies(denied, ctx)

    raw = _parse_json_body(request)
    try:
        round_number = int(raw.get("round_number"))
    except (TypeError, ValueError):
        return attach_identity_cookies(_json_error("Valid round_number is required.", status=400), ctx)

    fixture_ids = raw.get("fixture_ids")
    if not isinstance(fixture_ids, list):
        return attach_identity_cookies(_json_error("fixture_ids list is required.", status=400), ctx)

    try:
        reorder_round_fixtures(league.id, round_number, fixture_ids)
    except (LeagueServiceError, ValidationError) as exc:
        return attach_identity_cookies(_json_error(str(exc), status=400), ctx)

    return _dashboard_json_response(ctx, league, selected_team_id=raw.get("selected_team_id"))


@require_POST
def api_league_archive_view(request, league_id: int):
    ctx = resolve_visitor_context(request)
    league = _league_or_404(league_id)
    denied = _authorize_league_mutation(request, ctx, league)
    if denied:
        return attach_identity_cookies(denied, ctx)

    updated = archive_league(league.id)
    return attach_identity_cookies(
        JsonResponse(
            {
                "success": True,
                "status": updated.status,
                "status_label": updated.status_label,
            }
        ),
        ctx,
    )


@require_POST
def api_league_unarchive_view(request, league_id: int):
    ctx = resolve_visitor_context(request)
    league = _league_or_404(league_id)
    denied = _authorize_league_mutation(request, ctx, league)
    if denied:
        return attach_identity_cookies(denied, ctx)

    updated = unarchive_league(league.id)
    return attach_identity_cookies(
        JsonResponse(
            {
                "success": True,
                "status": updated.status,
                "status_label": updated.status_label,
            }
        ),
        ctx,
    )


@require_POST
def api_league_delete_view(request, league_id: int):
    ctx = resolve_visitor_context(request)
    league = _league_or_404(league_id)
    denied = _authorize_league_mutation(request, ctx, league)
    if denied:
        return attach_identity_cookies(denied, ctx)

    delete_league(league.id)
    return attach_identity_cookies(
        JsonResponse(
            {
                "success": True,
                "redirect_url": reverse("leagues_list"),
            }
        ),
        ctx,
    )
