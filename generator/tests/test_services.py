from decimal import Decimal

from django.test import TestCase

from generator.models import (
    ExcludedPairing,
    ExcludedTeam,
    GeneratedMatch,
    GenerationBatch,
    Team,
    UserPreferences,
)
from generator.services.history import (
    clear_match_history,
    delete_match_record,
    get_history_batches,
    get_history_summary,
    reset_exclusion_list,
    reset_history_and_exclusions,
)
from generator.services.match_generator import (
    GenerationParams,
    canonical_pair,
    generate_matches,
    sanitize_params,
)


class MatchGeneratorServiceTests(TestCase):
    def setUp(self):
        # Clubs across multiple exact star tiers (2.5, 3.0, 3.5, 4.0, 4.5)
        self.clubs = [
            Team.objects.create(
                name="Club TwoHalf",
                slug="club-25-men",
                category=Team.CATEGORY_CLUB,
                gender=Team.GENDER_MEN,
                country="England",
                division="EFL League One",
                strength=Decimal("2.5"),
            ),
            Team.objects.create(
                name="Club Three A",
                slug="club-30a-men",
                category=Team.CATEGORY_CLUB,
                gender=Team.GENDER_MEN,
                country="England",
                division="EFL Championship",
                strength=Decimal("3.0"),
            ),
            Team.objects.create(
                name="Club Three B",
                slug="club-30b-men",
                category=Team.CATEGORY_CLUB,
                gender=Team.GENDER_MEN,
                country="England",
                division="EFL Championship",
                strength=Decimal("3.0"),
            ),
            Team.objects.create(
                name="Club ThreeHalf A",
                slug="club-35a-men",
                category=Team.CATEGORY_CLUB,
                gender=Team.GENDER_MEN,
                country="England",
                division="EFL Championship",
                strength=Decimal("3.5"),
            ),
            Team.objects.create(
                name="Club ThreeHalf B",
                slug="club-35b-men",
                category=Team.CATEGORY_CLUB,
                gender=Team.GENDER_MEN,
                country="England",
                division="Premier League",
                strength=Decimal("3.5"),
            ),
            Team.objects.create(
                name="Club Four A",
                slug="club-40a-men",
                category=Team.CATEGORY_CLUB,
                gender=Team.GENDER_MEN,
                country="England",
                division="Premier League",
                strength=Decimal("4.0"),
            ),
            Team.objects.create(
                name="Club FourHalf A",
                slug="club-45a-men",
                category=Team.CATEGORY_CLUB,
                gender=Team.GENDER_MEN,
                country="England",
                division="Premier League",
                strength=Decimal("4.5"),
            ),
        ]
        self.countries = [
            Team.objects.create(
                name=f"Country {i}",
                slug=f"country-{i}-men",
                category=Team.CATEGORY_COUNTRY,
                gender=Team.GENDER_MEN,
                country="International Men",
                division="Men's National",
                strength=Decimal("4.5"),
            )
            for i in range(1, 4)
        ]
        self.prefs = UserPreferences.objects.create()

    def test_star_rating_inclusive_range_never_leaks_outside_bounds(self):
        # Range 3.0 to 3.5 -> ONLY the 4 teams rated 3.0 or 3.5 (6 pairings max); never 2.5 or 4.0!
        res = generate_matches(
            self.prefs.id,
            "sess-rating",
            GenerationParams(
                gender="men",
                team_type="club",
                min_strength=Decimal("3.0"),
                max_strength=Decimal("3.5"),
                count=10,
            ),
        )
        self.assertTrue(res.success)
        self.assertTrue(res.partial)
        self.assertEqual(res.generated_count, 6)

        allowed_ratings = {Decimal("3.0"), Decimal("3.5")}
        seen_ratings = set()
        for m in res.matches:
            h_s = Decimal(m["home"]["strength"])
            a_s = Decimal(m["away"]["strength"])
            self.assertIn(h_s, allowed_ratings)
            self.assertIn(a_s, allowed_ratings)
            seen_ratings.update([h_s, a_s])
        self.assertEqual(seen_ratings, allowed_ratings)

        # Single exact star boundary: 3.5 to 3.5 -> only the 2 teams at 3.5 (1 pair)
        res_exact = generate_matches(
            self.prefs.id,
            "sess-rating",
            GenerationParams(
                gender="men",
                team_type="club",
                min_strength=Decimal("3.5"),
                max_strength=Decimal("3.5"),
                count=5,
            ),
        )
        self.assertTrue(res_exact.success)
        self.assertEqual(res_exact.generated_count, 1)
        self.assertEqual(res_exact.matches[0]["home"]["strength"], "3.5")
        self.assertEqual(res_exact.matches[0]["away"]["strength"], "3.5")

    def test_invalid_star_rating_ranges_rejected(self):
        inverted = sanitize_params({"min_strength": "4.0", "max_strength": "3.5"})
        res_inv = generate_matches(self.prefs.id, "sess-bad", inverted)
        self.assertFalse(res_inv.success)
        self.assertIn("cannot be greater", res_inv.error_message)

        bad_step = sanitize_params({"min_strength": "3.2", "max_strength": "4.0"})
        res_step = generate_matches(self.prefs.id, "sess-bad", bad_step)
        self.assertFalse(res_step.success)
        self.assertIn("0.5 increments", res_step.error_message)

    def test_club_vs_club_and_country_vs_country_and_never_mixed(self):
        res_club = generate_matches(
            self.prefs.id,
            "session-a",
            GenerationParams(gender="men", team_type="club", count=6),
        )
        self.assertTrue(res_club.success)
        for m in res_club.matches:
            self.assertEqual(m["home"]["category"], Team.CATEGORY_CLUB)
            self.assertEqual(m["away"]["category"], Team.CATEGORY_CLUB)

        res_country = generate_matches(
            self.prefs.id,
            "session-a",
            GenerationParams(gender="men", team_type="country", count=3),
        )
        self.assertTrue(res_country.success)
        self.assertEqual(res_country.generated_count, 3)
        for m in res_country.matches:
            self.assertEqual(m["home"]["category"], Team.CATEGORY_COUNTRY)
            self.assertEqual(m["away"]["category"], Team.CATEGORY_COUNTRY)

        res_all = generate_matches(
            self.prefs.id,
            "session-a",
            GenerationParams(gender="men", team_type="all", count=15, exclude_previous=False),
        )
        self.assertTrue(res_all.success)
        for m in res_all.matches:
            self.assertEqual(m["home"]["category"], m["away"]["category"])

    def test_pairing_exclusion_vs_played_team_exclusion_and_star_interaction(self):
        # 4 clubs in 3.0..3.5 (Two 3.0 + Two 3.5)
        # Step A: Play 1 match with BOTH exclusions disabled -> records 1 pairing & 2 teams
        res1 = generate_matches(
            self.prefs.id,
            "sess-1",
            GenerationParams(
                gender="men",
                team_type="club",
                min_strength=Decimal("3.0"),
                max_strength=Decimal("3.5"),
                count=1,
                exclude_previous=False,
                exclude_played_teams=False,
            ),
        )
        self.assertTrue(res1.success)
        first_home_id = res1.matches[0]["home"]["id"]
        first_away_id = res1.matches[0]["away"]["id"]

        # Step B: With exclude_played_teams=True -> remaining 2 teams in 3.0..3.5 form exactly 1 match!
        # Neither first_home_id nor first_away_id can appear again, nor any 2.5/4.0 team!
        res2 = generate_matches(
            self.prefs.id,
            "sess-2",
            GenerationParams(
                gender="men",
                team_type="club",
                min_strength=Decimal("3.0"),
                max_strength=Decimal("3.5"),
                count=5,
                exclude_previous=False,
                exclude_played_teams=True,
            ),
        )
        self.assertTrue(res2.success)
        self.assertTrue(res2.partial)
        self.assertEqual(res2.generated_count, 1)
        m2_ids = {res2.matches[0]["home"]["id"], res2.matches[0]["away"]["id"]}
        self.assertTrue(m2_ids.isdisjoint({first_home_id, first_away_id}))
        self.assertIn(Decimal(res2.matches[0]["home"]["strength"]), {Decimal("3.0"), Decimal("3.5")})
        self.assertIn(Decimal(res2.matches[0]["away"]["strength"]), {Decimal("3.0"), Decimal("3.5")})

        # Step C: Now ALL 4 teams in 3.0..3.5 have played -> 0 matches remain!
        # Must NOT leak 4.0/4.5 teams or reuse played teams!
        res3 = generate_matches(
            self.prefs.id,
            "sess-2",
            GenerationParams(
                gender="men",
                team_type="club",
                min_strength=Decimal("3.0"),
                max_strength=Decimal("3.5"),
                count=1,
                exclude_previous=False,
                exclude_played_teams=True,
            ),
        )
        self.assertFalse(res3.success)
        self.assertEqual(res3.generated_count, 0)
        self.assertIn("Exclude Played Teams", res3.error_message)

        # Step D: Turn OFF exclude_played_teams, turn ON exclude_previous (pairings only) ->
        # The 2 pairings already played are excluded, while the remaining 4 cross-pairings ARE allowed!
        res4 = generate_matches(
            self.prefs.id,
            "sess-3",
            GenerationParams(
                gender="men",
                team_type="club",
                min_strength=Decimal("3.0"),
                max_strength=Decimal("3.5"),
                count=10,
                exclude_previous=True,
                exclude_played_teams=False,
            ),
        )
        self.assertTrue(res4.success)
        self.assertEqual(res4.generated_count, 4)

    def test_unlimited_history_no_cap(self):
        # Generate > 60 historical records across 10 batches -> all retained indefinitely
        for idx in range(10):
            res = generate_matches(
                self.prefs.id,
                f"sess-{idx}",
                GenerationParams(gender="men", team_type="club", count=7, exclude_previous=False),
            )
            self.assertTrue(res.success)
            self.assertEqual(res.generated_count, 7)

        summary = get_history_summary(self.prefs, "sess-9")
        self.assertEqual(summary["total_matches"], 70)
        batches = get_history_batches(self.prefs, "sess-9")
        self.assertEqual(len(batches), 10)
        self.assertEqual(sum(len(b["matches"]) for b in batches), 70)

    def test_history_session_distinction_and_independent_clear_and_reset(self):
        generate_matches(
            self.prefs.id,
            "old-session",
            GenerationParams(
                gender="men",
                team_type="country",
                count=2,
                exclude_previous=True,
                exclude_played_teams=True,
            ),
        )
        generate_matches(
            self.prefs.id,
            "curr-session",
            GenerationParams(
                gender="men",
                team_type="club",
                count=2,
                exclude_previous=True,
                exclude_played_teams=True,
            ),
        )

        self.prefs.refresh_from_db()
        self.assertTrue(self.prefs.exclude_previous_matches)
        self.assertTrue(self.prefs.exclude_played_teams)

        summary = get_history_summary(self.prefs, "curr-session")
        # 3 countries -> max 1 disjoint country match + 2 disjoint club matches = 3
        self.assertEqual(summary["total_matches"], 3)
        self.assertEqual(summary["current_session_matches"], 2)
        self.assertEqual(summary["previous_session_matches"], 1)
        self.assertEqual(summary["excluded_pairings_count"], 3)
        self.assertEqual(summary["excluded_teams_count"], 6)

        curr_batches = get_history_batches(self.prefs, "curr-session", session_scope="current")
        one_match_id = curr_batches[0]["matches"][0].id
        self.assertTrue(delete_match_record(self.prefs, one_match_id))
        self.assertEqual(GeneratedMatch.objects.filter(batch__preferences=self.prefs).count(), 2)

        # Reset exclusions WITHOUT deleting match history
        reset_exclusion_list(self.prefs)
        self.assertEqual(ExcludedPairing.objects.filter(preferences=self.prefs).count(), 0)
        self.assertEqual(ExcludedTeam.objects.filter(preferences=self.prefs).count(), 0)
        self.assertEqual(GeneratedMatch.objects.filter(batch__preferences=self.prefs).count(), 2)

        # Clear match history WITHOUT resetting preferences
        clear_match_history(self.prefs)
        self.assertEqual(GenerationBatch.objects.filter(preferences=self.prefs).count(), 0)
        self.prefs.refresh_from_db()
        self.assertTrue(self.prefs.exclude_previous_matches)
        self.assertTrue(self.prefs.exclude_played_teams)

        # Generate again, then verify combined atomic reset_history_and_exclusions
        generate_matches(
            self.prefs.id,
            "curr-session",
            GenerationParams(
                gender="men",
                team_type="club",
                count=1,
                exclude_previous=True,
                exclude_played_teams=True,
            ),
        )
        counts = reset_history_and_exclusions(self.prefs)
        self.assertEqual(counts["deleted_matches"], 1)
        self.assertGreaterEqual(counts["deleted_exclusions"], 3)
        self.assertEqual(GeneratedMatch.objects.filter(batch__preferences=self.prefs).count(), 0)
        self.assertEqual(ExcludedPairing.objects.filter(preferences=self.prefs).count(), 0)
        self.assertEqual(ExcludedTeam.objects.filter(preferences=self.prefs).count(), 0)
        self.prefs.refresh_from_db()
        self.assertTrue(self.prefs.exclude_previous_matches)
        self.assertTrue(self.prefs.exclude_played_teams)
