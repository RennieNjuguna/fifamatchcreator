import io
import json
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import Client, TestCase
from django.urls import reverse

from generator.models import (
    ExcludedPairing,
    ExcludedTeam,
    Fixture,
    GeneratedMatch,
    GenerationBatch,
    League,
    LeagueParticipant,
    Team,
    UserPreferences,
)
from generator.services.history import get_history_summary
from generator.services.identity import VISITOR_COOKIE_NAME
from generator.services.league import (
    LeagueConfigInput,
    LeagueServiceError,
    add_manual_participant,
    archive_league,
    calculate_league_standings,
    calculate_league_statistics,
    calculate_team_performance,
    confirm_league_teams,
    create_league,
    delete_fixture_result,
    generate_league_fixtures,
    get_league_dashboard_data,
    record_fixture_result,
    remove_manual_participant,
    reorder_round_fixtures,
    replace_participant_randomly,
    select_random_teams_for_league,
    set_manual_teams_for_league,
    toggle_participant_lock,
    unarchive_league,
    unlock_league_teams,
    update_fixture_schedule,
)
from generator.services.match_generator import GenerationParams, generate_matches


class LeagueManagementTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_teams")

    def setUp(self):
        self.prefs = UserPreferences.objects.create()
        self.epl_clubs = list(
            Team.objects.filter(
                is_active=True,
                category=Team.CATEGORY_CLUB,
                gender=Team.GENDER_MEN,
                country="England",
                division="Premier League",
            ).order_by("id")[:10]
        )
        self.country_teams = list(
            Team.objects.filter(
                is_active=True,
                category=Team.CATEGORY_COUNTRY,
                gender=Team.GENDER_MEN,
            ).order_by("id")[:8]
        )
        self.women_clubs = list(
            Team.objects.filter(
                is_active=True,
                category=Team.CATEGORY_CLUB,
                gender=Team.GENDER_WOMEN,
            ).order_by("id")[:6]
        )

    def _make_confirmed_league(
        self,
        name="Test Premier Cup",
        teams=None,
        fmt=League.FORMAT_SINGLE,
        team_type=Team.CATEGORY_CLUB,
        gender=UserPreferences.GENDER_FILTER_MEN,
        tie_breaker=League.TIE_BREAKER_H2H,
    ) -> League:
        teams = teams or self.epl_clubs[:6]
        league = create_league(
            LeagueConfigInput(
                name=name,
                number_of_teams=len(teams),
                format=fmt,
                gender=gender,
                team_type=team_type,
                min_strength=Decimal("0.5"),
                max_strength=Decimal("5.0"),
                tie_breaker=tie_breaker,
            ),
            owner=self.prefs,
        )
        set_manual_teams_for_league(league.id, [t.id for t in teams])
        confirm_league_teams(league.id)
        league.refresh_from_db()
        return league

    def test_1_configurable_team_counts_and_league_creation(self):
        for count in (3, 5, 6, 8, 12):
            lg = create_league(
                LeagueConfigInput(
                    name=f"Cup {count}",
                    number_of_teams=count,
                    format=League.FORMAT_SINGLE,
                    gender=UserPreferences.GENDER_FILTER_MEN,
                    team_type=Team.CATEGORY_CLUB,
                    min_strength=Decimal("3.0"),
                    max_strength=Decimal("5.0"),
                ),
                owner=self.prefs,
            )
            self.assertEqual(lg.number_of_teams, count)
            self.assertEqual(lg.status, League.STATUS_DRAFT)

        with self.assertRaises(ValidationError):
            create_league(
                LeagueConfigInput(
                    name="Too Small",
                    number_of_teams=1,
                    format=League.FORMAT_SINGLE,
                    gender=UserPreferences.GENDER_FILTER_MEN,
                    team_type=Team.CATEGORY_CLUB,
                    min_strength=Decimal("0.5"),
                    max_strength=Decimal("5.0"),
                )
            )

    def test_2_and_3_random_selection_respects_filters_locks_replace_and_no_duplicates(self):
        league = create_league(
            LeagueConfigInput(
                name="Four To Five Star Club League",
                number_of_teams=6,
                format=League.FORMAT_SINGLE,
                gender=UserPreferences.GENDER_FILTER_MEN,
                team_type=Team.CATEGORY_CLUB,
                min_strength=Decimal("4.0"),
                max_strength=Decimal("5.0"),
                country_filter="England",
                division_filter="Premier League",
            ),
            owner=self.prefs,
        )

        # First random selection
        p1 = select_random_teams_for_league(league.id)
        self.assertEqual(len(p1), 6)
        ids_1 = [p["team_id"] for p in p1]
        self.assertEqual(len(set(ids_1)), 6)
        for p in p1:
            t = p["team"]
            self.assertEqual(t["gender"], Team.GENDER_MEN)
            self.assertEqual(t["category"], Team.CATEGORY_CLUB)
            self.assertEqual(t["country"], "England")
            self.assertEqual(t["division"], "Premier League")
            self.assertGreaterEqual(Decimal(t["strength"]), Decimal("4.0"))
            self.assertLessEqual(Decimal(t["strength"]), Decimal("5.0"))

        # Lock first two teams, re-randomize -> locked teams stay, still 6 unique teams
        locked_ids = {ids_1[0], ids_1[1]}
        toggle_participant_lock(league.id, ids_1[0], locked=True)
        toggle_participant_lock(league.id, ids_1[1], locked=True)

        p2 = select_random_teams_for_league(league.id)
        ids_2 = [p["team_id"] for p in p2]
        self.assertEqual(len(ids_2), 6)
        self.assertEqual(len(set(ids_2)), 6)
        self.assertTrue(locked_ids.issubset(set(ids_2)))

        # Replacing a locked team is rejected; replacing an unlocked team succeeds with a unique team
        with self.assertRaises(LeagueServiceError):
            replace_participant_randomly(league.id, ids_1[0])

        unlocked_id = next(tid for tid in ids_2 if tid not in locked_ids)
        p3 = replace_participant_randomly(league.id, unlocked_id)
        ids_3 = [p["team_id"] for p in p3]
        self.assertEqual(len(ids_3), 6)
        self.assertEqual(len(set(ids_3)), 6)
        self.assertNotIn(unlocked_id, ids_3)

    def test_4_manual_selection_prevents_duplicates_and_category_mismatch(self):
        league = create_league(
            LeagueConfigInput(
                name="Manual Club League",
                number_of_teams=4,
                format=League.FORMAT_SINGLE,
                gender=UserPreferences.GENDER_FILTER_MEN,
                team_type=Team.CATEGORY_CLUB,
                min_strength=Decimal("0.5"),
                max_strength=Decimal("5.0"),
            ),
            owner=self.prefs,
        )

        t1, t2, t3, t4, t5 = self.epl_clubs[:5]
        add_manual_participant(league.id, t1.id)
        add_manual_participant(league.id, t2.id)

        # Duplicate blocked
        with self.assertRaises(LeagueServiceError):
            add_manual_participant(league.id, t1.id)

        # Country team blocked in Club league
        with self.assertRaises(LeagueServiceError):
            add_manual_participant(league.id, self.country_teams[0].id)

        # Women's team blocked in Men's league
        with self.assertRaises(LeagueServiceError):
            add_manual_participant(league.id, self.women_clubs[0].id)

        # Cannot confirm before reaching target team count
        with self.assertRaises(LeagueServiceError):
            confirm_league_teams(league.id)

        add_manual_participant(league.id, t3.id)
        add_manual_participant(league.id, t4.id)

        # Exceeding target count blocked
        with self.assertRaises(LeagueServiceError):
            add_manual_participant(league.id, t5.id)

        remove_manual_participant(league.id, t4.id)
        add_manual_participant(league.id, t5.id)
        self.assertEqual(league.participants.count(), 4)

    def test_confirmation_and_permanent_roster_lock_after_fixture_generation(self):
        league = create_league(
            LeagueConfigInput(
                name="Lock Integrity Cup",
                number_of_teams=4,
                format=League.FORMAT_SINGLE,
                gender=UserPreferences.GENDER_FILTER_MEN,
                team_type=Team.CATEGORY_CLUB,
                min_strength=Decimal("0.5"),
                max_strength=Decimal("5.0"),
            ),
            owner=self.prefs,
        )
        set_manual_teams_for_league(league.id, [t.id for t in self.epl_clubs[:4]])

        # Cannot generate fixtures before confirming teams
        with self.assertRaises(LeagueServiceError):
            generate_league_fixtures(league.id)

        confirm_league_teams(league.id)
        # Confirmed teams cannot be mutated accidentally without unlocking
        with self.assertRaises(LeagueServiceError):
            remove_manual_participant(league.id, self.epl_clubs[0].id)

        # Unlock works ONLY before fixtures are generated
        unlock_league_teams(league.id)
        confirm_league_teams(league.id)
        generate_league_fixtures(league.id)

        # After fixture generation, unlocking or altering teams is permanently blocked
        with self.assertRaises(LeagueServiceError):
            unlock_league_teams(league.id)
        with self.assertRaises(LeagueServiceError):
            select_random_teams_for_league(league.id)
        with self.assertRaises(LeagueServiceError):
            set_manual_teams_for_league(league.id, [t.id for t in self.epl_clubs[4:8]])
        with self.assertRaises(LeagueServiceError):
            generate_league_fixtures(league.id)

    def test_6_and_7_six_teams_single_round_robin_15_fixtures_5_matches_each(self):
        teams = self.epl_clubs[:6]
        league = self._make_confirmed_league(
            name="6-Team SRR", teams=teams, fmt=League.FORMAT_SINGLE
        )
        fixtures = generate_league_fixtures(league.id)

        self.assertEqual(len(fixtures), 15)
        self.assertEqual(league.rounds.count(), 5)

        # Every team plays exactly 5 matches, and every unique pair meets once
        counts = {t.id: 0 for t in teams}
        pairs = set()
        for fx in fixtures:
            counts[fx.home_team_id] += 1
            counts[fx.away_team_id] += 1
            pair = tuple(sorted((fx.home_team_id, fx.away_team_id)))
            self.assertNotIn(pair, pairs)
            pairs.add(pair)

        self.assertEqual(len(pairs), 15)
        for tid, cnt in counts.items():
            self.assertEqual(cnt, 5)

        # No bye teams for even team count
        self.assertTrue(all(r.bye_team is None for r in league.rounds.all()))

    def test_8_six_teams_double_round_robin_30_fixtures_reversed_home_away(self):
        teams = self.epl_clubs[:6]
        league = self._make_confirmed_league(
            name="6-Team DRR", teams=teams, fmt=League.FORMAT_DOUBLE
        )
        fixtures = generate_league_fixtures(league.id)

        self.assertEqual(len(fixtures), 30)
        self.assertEqual(league.rounds.count(), 10)

        ordered_pairs = [(fx.home_team_id, fx.away_team_id) for fx in fixtures]
        self.assertEqual(len(set(ordered_pairs)), 30)

        home_counts = {t.id: 0 for t in teams}
        away_counts = {t.id: 0 for t in teams}
        for fx in fixtures:
            home_counts[fx.home_team_id] += 1
            away_counts[fx.away_team_id] += 1
            self.assertIn((fx.away_team_id, fx.home_team_id), ordered_pairs)

        for t in teams:
            self.assertEqual(home_counts[t.id], 5)
            self.assertEqual(away_counts[t.id], 5)

    def test_9_odd_team_counts_handle_bye_rounds(self):
        teams = self.epl_clubs[:5]
        league = self._make_confirmed_league(
            name="5-Team Odd SRR", teams=teams, fmt=League.FORMAT_SINGLE
        )
        fixtures = generate_league_fixtures(league.id)

        self.assertEqual(len(fixtures), 10)
        rounds = list(league.rounds.order_by("round_number"))
        self.assertEqual(len(rounds), 5)

        bye_ids = [r.bye_team_id for r in rounds]
        self.assertEqual(set(bye_ids), {t.id for t in teams})

        # Each round has 2 fixtures (4 active teams) + 1 bye team = all 5 teams accounted for
        for rnd in rounds:
            round_fx = [f for f in fixtures if f.round_number == rnd.round_number]
            self.assertEqual(len(round_fx), 2)
            playing_ids = {f.home_team_id for f in round_fx} | {f.away_team_id for f in round_fx}
            self.assertEqual(len(playing_ids), 4)
            self.assertNotIn(rnd.bye_team_id, playing_ids)
            self.assertEqual(playing_ids | {rnd.bye_team_id}, {t.id for t in teams})

    def test_10_and_11_results_update_and_recalculate_standings_and_stats(self):
        teams = self.epl_clubs[:4]
        league = self._make_confirmed_league(
            name="Standings Calc League", teams=teams, fmt=League.FORMAT_SINGLE
        )
        fixtures = generate_league_fixtures(league.id)

        f1 = fixtures[0]
        f2 = fixtures[1]
        # f1: Home wins 3-1 (+3 pts, GD +2)
        record_fixture_result(league.id, f1.id, 3, 1)
        # f2: Draw 2-2 (+1 pt each)
        record_fixture_result(league.id, f2.id, 2, 2)

        standings = calculate_league_standings(league)
        by_id = {row["team_id"]: row for row in standings}

        self.assertEqual(standings[0]["team_id"], f1.home_team_id)
        self.assertEqual(by_id[f1.home_team_id]["points"], 3)
        self.assertEqual(by_id[f1.home_team_id]["won"], 1)
        self.assertEqual(by_id[f1.home_team_id]["gf"], 3)
        self.assertEqual(by_id[f1.home_team_id]["ga"], 1)
        self.assertEqual(by_id[f1.home_team_id]["gd"], 2)

        self.assertEqual(by_id[f1.away_team_id]["points"], 0)
        self.assertEqual(by_id[f1.away_team_id]["lost"], 1)

        self.assertEqual(by_id[f2.home_team_id]["points"], 1)
        self.assertEqual(by_id[f2.away_team_id]["points"], 1)

        stats = calculate_league_statistics(league)
        self.assertEqual(stats["completed_matches"], 2)
        self.assertEqual(stats["remaining_matches"], 4)
        self.assertEqual(stats["total_goals"], 8)
        self.assertEqual(stats["average_goals_display"], "4.00")
        self.assertEqual(stats["highest_scoring_match"]["id"], f1.id)  # 4 goals tie, max(3,1) > max(2,2)

        # Edit f1 from 3-1 to 0-4 (away team surges to top!)
        record_fixture_result(league.id, f1.id, 0, 4)
        standings_edited = calculate_league_standings(league)
        by_id_edited = {row["team_id"]: row for row in standings_edited}
        self.assertEqual(standings_edited[0]["team_id"], f1.away_team_id)
        self.assertEqual(by_id_edited[f1.away_team_id]["points"], 3)
        self.assertEqual(by_id_edited[f1.away_team_id]["gd"], 4)
        self.assertEqual(by_id_edited[f1.home_team_id]["points"], 0)
        self.assertEqual(by_id_edited[f1.home_team_id]["gd"], -4)

        # Delete f1 result -> f1 reverts to Scheduled, f2 draw teams lead with 1 pt
        delete_fixture_result(league.id, f1.id)
        f1.refresh_from_db()
        self.assertEqual(f1.status, Fixture.STATUS_SCHEDULED)
        self.assertIsNone(f1.home_score)
        self.assertIsNone(f1.away_score)

        standings_deleted = calculate_league_standings(league)
        by_id_del = {row["team_id"]: row for row in standings_deleted}
        self.assertEqual(by_id_del[f1.home_team_id]["played"], 0)
        self.assertEqual(by_id_del[f1.home_team_id]["points"], 0)
        self.assertEqual(by_id_del[f1.away_team_id]["played"], 0)
        self.assertEqual(by_id_del[f2.home_team_id]["points"], 1)

        # Team performance inspection
        perf = calculate_team_performance(league, f2.home_team_id)
        self.assertEqual(perf["played"], 1)
        self.assertEqual(perf["drawn"], 1)
        self.assertEqual(len(perf["matches"]), 3)

    def test_head_to_head_tie_breaker_and_scheduling_statuses(self):
        t0, t1, t2 = self.epl_clubs[:3]
        league = self._make_confirmed_league(
            name="Tie-Breaker Cup",
            teams=[t0, t1, t2],
            fmt=League.FORMAT_SINGLE,
            tie_breaker=League.TIE_BREAKER_H2H,
        )
        fixtures = generate_league_fixtures(league.id)

        # Make t0 and t1 end on identical Pts, GD, GF, but t1 beat t0 head-to-head!
        for fx in fixtures:
            pair = {fx.home_team_id, fx.away_team_id}
            if pair == {t0.id, t1.id}:
                # t1 beats t0 1-0
                if fx.home_team_id == t1.id:
                    record_fixture_result(league.id, fx.id, 1, 0)
                else:
                    record_fixture_result(league.id, fx.id, 0, 1)
            elif pair == {t0.id, t2.id}:
                # t0 beats t2 2-1 -> t0 now has 3 pts, GF=2, GA=2, GD=0
                if fx.home_team_id == t0.id:
                    record_fixture_result(league.id, fx.id, 2, 1)
                else:
                    record_fixture_result(league.id, fx.id, 1, 2)
            else:
                # t2 beats t1 2-1 -> t1 now has 3 pts, GF=2, GA=2, GD=0
                if fx.home_team_id == t2.id:
                    record_fixture_result(league.id, fx.id, 2, 1)
                else:
                    record_fixture_result(league.id, fx.id, 1, 2)

        # All 3 teams have 3 pts, GD=0, GF=2, AND H2H circular? Wait: t1 beat t0, t0 beat t2, t2 beat t1 -> all 3 pts H2H!
        # Let's test pure 2-way tie with 4 teams so t1 strictly leads t0 on H2H!
        teams4 = self.epl_clubs[:4]
        league2 = self._make_confirmed_league(
            name="2-Way H2H Cup",
            teams=teams4,
            fmt=League.FORMAT_SINGLE,
            tie_breaker=League.TIE_BREAKER_H2H,
        )
        fxs2 = generate_league_fixtures(league2.id)
        a, b, c, d = teams4
        # Make A and B both finish with 6 pts, GD +1, GF 3, and B beat A H2H!
        for fx in fxs2:
            pair = {fx.home_team_id, fx.away_team_id}
            if pair == {a.id, b.id}:
                # B beats A 1-0
                hs, aws = (1, 0) if fx.home_team_id == b.id else (0, 1)
                record_fixture_result(league2.id, fx.id, hs, aws)
            elif pair == {a.id, c.id}:
                # A beats C 2-1
                hs, aws = (2, 1) if fx.home_team_id == a.id else (1, 2)
                record_fixture_result(league2.id, fx.id, hs, aws)
            elif pair == {a.id, d.id}:
                # A beats D 1-0
                hs, aws = (1, 0) if fx.home_team_id == a.id else (0, 1)
                record_fixture_result(league2.id, fx.id, hs, aws)
            elif pair == {b.id, c.id}:
                # B beats C 1-0
                hs, aws = (1, 0) if fx.home_team_id == b.id else (0, 1)
                record_fixture_result(league2.id, fx.id, hs, aws)
            elif pair == {b.id, d.id}:
                # D beats B 2-1 -> B totals: P3 W2 L1 GF3 GA2 GD+1 Pts6
                hs, aws = (2, 1) if fx.home_team_id == d.id else (1, 2)
                record_fixture_result(league2.id, fx.id, hs, aws)
            else:
                # C vs D: 0-0 draw
                record_fixture_result(league2.id, fx.id, 0, 0)

        st2 = calculate_league_standings(league2)
        self.assertEqual(st2[0]["team_id"], b.id)
        self.assertEqual(st2[1]["team_id"], a.id)
        self.assertEqual(st2[0]["points"], st2[1]["points"])
        self.assertEqual(st2[0]["gd"], st2[1]["gd"])
        self.assertEqual(st2[0]["gf"], st2[1]["gf"])

        # Complete status auto-transition + postpone/reopen + reorder + date
        league2.refresh_from_db()
        self.assertEqual(league2.status, League.STATUS_COMPLETED)

        first_fx = fxs2[0]
        update_fixture_schedule(
            league2.id, first_fx.id, status=Fixture.STATUS_POSTPONED, match_date="2026-12-20T18:30", update_match_date=True
        )
        first_fx.refresh_from_db()
        league2.refresh_from_db()
        self.assertEqual(first_fx.status, Fixture.STATUS_POSTPONED)
        self.assertIsNone(first_fx.home_score)
        self.assertEqual(league2.status, League.STATUS_ACTIVE)

        r1_ids = list(league2.fixtures.filter(round_number=1).order_by("sort_order", "id").values_list("id", flat=True))
        reversed_ids = list(reversed(r1_ids))
        reordered = reorder_round_fixtures(league2.id, 1, reversed_ids)
        self.assertEqual([f.id for f in reordered], reversed_ids)

    def test_12_13_14_independent_leagues_match_generator_isolation_and_team_integrity(self):
        before_team_snapshot = list(
            Team.objects.order_by("id").values_list("id", "name", "slug", "strength", "logo_url")
        )

        # Run a normal Match Generator draw first
        gen_res = generate_matches(
            self.prefs.id,
            "sess-iso",
            GenerationParams(
                gender="men",
                team_type="club",
                count=2,
                exclude_previous=True,
                exclude_played_teams=True,
            ),
        )
        self.assertTrue(gen_res.success)
        summary_before = get_history_summary(self.prefs, "sess-iso")

        # Create two independent leagues sharing overlapping teams
        l1 = self._make_confirmed_league(name="League Alpha", teams=self.epl_clubs[:4])
        l2 = self._make_confirmed_league(name="League Beta", teams=self.epl_clubs[:4])
        fxs1 = generate_league_fixtures(l1.id)
        fxs2 = generate_league_fixtures(l2.id)

        record_fixture_result(l1.id, fxs1[0].id, 5, 0)
        record_fixture_result(l2.id, fxs2[0].id, 0, 2)

        st1 = {r["team_id"]: r for r in calculate_league_standings(l1)}
        st2 = {r["team_id"]: r for r in calculate_league_standings(l2)}
        self.assertEqual(st1[fxs1[0].home_team_id]["points"], 3)
        self.assertEqual(st1[fxs1[0].home_team_id]["gf"], 5)
        self.assertEqual(st2[fxs2[0].away_team_id]["points"], 3)
        self.assertEqual(st2[fxs2[0].away_team_id]["gf"], 2)
        self.assertEqual(sum(r["played"] for r in st1.values()), 2)
        self.assertEqual(sum(r["played"] for r in st2.values()), 2)

        # Match Generator history & exclusions completely untouched by League fixtures/results!
        summary_after = get_history_summary(self.prefs, "sess-iso")
        self.assertEqual(summary_before, summary_after)
        self.assertEqual(GeneratedMatch.objects.filter(batch__preferences=self.prefs).count(), 2)

        # Existing Team database records & logos completely unchanged!
        after_team_snapshot = list(
            Team.objects.order_by("id").values_list("id", "name", "slug", "strength", "logo_url")
        )
        self.assertEqual(before_team_snapshot, after_team_snapshot)

    def test_views_auth_share_archive_and_exports(self):
        owner_client = Client()
        create_resp = owner_client.post(
            "/api/leagues/create/",
            data=json.dumps(
                {
                    "name": "API Cup 2027",
                    "number_of_teams": 4,
                    "format": "single_round_robin",
                    "gender": "men",
                    "team_type": "club",
                    "min_strength": "4.0",
                    "max_strength": "5.0",
                    "country": "England",
                    "division": "Premier League",
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(create_resp.status_code, 200)
        league_id = create_resp.json()["league_id"]

        # Randomize, confirm, and generate fixtures via API
        r_rand = owner_client.post(f"/api/leagues/{league_id}/select-random/", content_type="application/json")
        self.assertTrue(r_rand.json()["success"])
        self.assertEqual(r_rand.json()["selected_count"], 4)

        r_conf = owner_client.post(f"/api/leagues/{league_id}/confirm-teams/", content_type="application/json")
        self.assertTrue(r_conf.json()["teams_confirmed"])

        r_gen = owner_client.post(f"/api/leagues/{league_id}/generate-fixtures/", content_type="application/json")
        self.assertTrue(r_gen.json()["success"])
        self.assertEqual(r_gen.json()["fixture_count"], 6)

        league = League.objects.get(pk=league_id)
        fx = league.fixtures.first()

        # Submit result as owner
        r_res = owner_client.post(
            f"/api/leagues/{league_id}/fixtures/{fx.id}/result/",
            data=json.dumps({"home_score": 2, "away_score": 1}),
            content_type="application/json",
        )
        self.assertEqual(r_res.status_code, 200)
        self.assertTrue(r_res.json()["success"])

        # Another anonymous visitor cannot mutate owner's league (403), but CAN view public share link
        other_client = Client()
        r_unauth = other_client.post(
            f"/api/leagues/{league_id}/fixtures/{fx.id}/delete-result/",
            content_type="application/json",
        )
        self.assertEqual(r_unauth.status_code, 403)

        share_resp = other_client.get(reverse("league_share", kwargs={"share_token": str(league.share_token)}))
        self.assertEqual(share_resp.status_code, 200)
        self.assertContains(share_resp, "API Cup 2027")
        self.assertContains(share_resp, "Public Read-Only View")

        # Staff user IS authorized to edit results
        User = get_user_model()
        staff = User.objects.create_user(username="mod", password="pw", is_staff=True)
        staff_client = Client()
        staff_client.force_login(staff)
        r_staff = staff_client.post(
            f"/api/leagues/{league_id}/fixtures/{fx.id}/result/",
            data=json.dumps({"home_score": 3, "away_score": 0}),
            content_type="application/json",
        )
        self.assertEqual(r_staff.status_code, 200)

        # Dashboard, All Leagues, and Create pages render cleanly
        for url in ("/leagues", "/leagues/create", f"/leagues/{league_id}"):
            resp = owner_client.get(url)
            self.assertEqual(resp.status_code, 200)

        # Archive & unarchive
        r_arch = owner_client.post(f"/api/leagues/{league_id}/archive/", content_type="application/json")
        self.assertEqual(r_arch.json()["status"], League.STATUS_ARCHIVED)
        r_unarch = owner_client.post(f"/api/leagues/{league_id}/unarchive/", content_type="application/json")
        self.assertEqual(r_unarch.json()["status"], League.STATUS_ACTIVE)

        # Excel (.xlsx) and PDF (.pdf) exports validate cleanly
        xlsx_resp = owner_client.get(f"/leagues/{league_id}/export/excel")
        self.assertEqual(xlsx_resp.status_code, 200)
        import openpyxl

        wb = openpyxl.load_workbook(io.BytesIO(xlsx_resp.content))
        self.assertEqual(wb.sheetnames, ["Standings", "Fixtures", "Overview"])
        self.assertEqual(wb["Standings"]["B1"].value, "Team")

        pdf_resp = owner_client.get(f"/leagues/{league_id}/export/pdf")
        self.assertEqual(pdf_resp.status_code, 200)
        self.assertTrue(pdf_resp.content.startswith(b"%PDF-1.4"))
        import fitz

        doc = fitz.open(stream=pdf_resp.content, filetype="pdf")
        full_text = "\n".join(page.get_text() for page in doc)
        self.assertIn("API Cup 2027", full_text)
        self.assertIn("STANDINGS", full_text)
        self.assertIn("FIXTURES & RESULTS", full_text)

    def test_standings_form_direction_chronological_order_and_latest_indicator(self):
        teams = self.epl_clubs[:4]
        league = self._make_confirmed_league(
            name="Form Direction League", teams=teams, fmt=League.FORMAT_SINGLE
        )
        fixtures = list(generate_league_fixtures(league.id))
        target = teams[0]
        target_fxs = sorted(
            [f for f in fixtures if f.home_team_id == target.id or f.away_team_id == target.id],
            key=lambda f: f.round_number,
        )
        self.assertEqual(len(target_fxs), 3)

        # Enter Round 3 result FIRST (loss), Round 1 SECOND (win), Round 2 THIRD (draw).
        # Chronological form must still be ['W', 'D', 'L'] with Round 3 marked as latest!
        desired_scores = {
            target_fxs[0].id: (2, 0),  # R1: W
            target_fxs[1].id: (1, 1),  # R2: D
            target_fxs[2].id: (0, 3),  # R3: L (Latest)
        }
        for fx in (target_fxs[2], target_fxs[0], target_fxs[1]):
            t_score, o_score = desired_scores[fx.id]
            if fx.home_team_id == target.id:
                record_fixture_result(league.id, fx.id, t_score, o_score)
            else:
                record_fixture_result(league.id, fx.id, o_score, t_score)

        standings = calculate_league_standings(league)
        row = next(r for r in standings if r["team_id"] == target.id)
        self.assertEqual(row["form"], ["W", "D", "L"])
        self.assertEqual(len(row["form_details"]), 3)
        self.assertEqual([d["round_number"] for d in row["form_details"]], [1, 2, 3])
        self.assertEqual([d["is_latest"] for d in row["form_details"]], [False, False, True])
        self.assertTrue(row["form_details"][-1]["tooltip"].startswith("Latest · R3"))

        client = Client()
        share_resp = client.get(reverse("league_share", kwargs={"share_token": str(league.share_token)}))
        self.assertContains(share_resp, 'data-form-latest="true"')
        self.assertContains(share_resp, "Oldest → Latest")

    def test_league_finale_podium_awards_and_roasts_lifecycle(self):
        teams = self.epl_clubs[:4]
        league = self._make_confirmed_league(
            name="Finale Ceremony League", teams=teams, fmt=League.FORMAT_SINGLE
        )
        fixtures = list(generate_league_fixtures(league.id))

        # Incomplete league -> finale must be None
        for fx in fixtures[:-1]:
            record_fixture_result(league.id, fx.id, 1, 0)
        partial_data = get_league_dashboard_data(league)
        self.assertIsNone(partial_data["finale"])

        # Complete final match with a big blowout (4-0) -> finale populates!
        last_fx = fixtures[-1]
        record_fixture_result(league.id, last_fx.id, 4, 0)
        league.refresh_from_db()
        self.assertEqual(league.status, League.STATUS_COMPLETED)

        done_data = get_league_dashboard_data(league)
        finale = done_data["finale"]
        self.assertIsNotNone(finale)
        self.assertEqual(len(finale["podium"]), 3)
        self.assertEqual([p["rank"] for p in finale["podium"]], [1, 2, 3])
        self.assertEqual(finale["podium"][0]["medal_label"], "Champion")
        self.assertEqual(finale["awards"]["biggest_win"]["margin"], 4)
        self.assertGreaterEqual(len(finale["roasts"]), 2)
        tags = {r["tag"] for r in finale["roasts"]}
        self.assertIn("Controller Disconnected", tags)

        # Public share view renders the Championship Podium and Roasts
        client = Client()
        share_resp = client.get(reverse("league_share", kwargs={"share_token": str(league.share_token)}))
        self.assertContains(share_resp, "League Champions!")
        self.assertContains(share_resp, "End-of-Season Roasts")
        self.assertContains(share_resp, 'data-podium-rank="1"')

        # Deleting a match result reverts league to active and hides finale again
        delete_fixture_result(league.id, last_fx.id)
        league.refresh_from_db()
        self.assertEqual(league.status, League.STATUS_ACTIVE)
        reopened_data = get_league_dashboard_data(league)
        self.assertIsNone(reopened_data["finale"])
