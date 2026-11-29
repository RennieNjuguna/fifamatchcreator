from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.test import TestCase

from generator.models import (
    ExcludedPairing,
    GeneratedMatch,
    GenerationBatch,
    Team,
    UserPreferences,
    WeeklyFeaturedMatch,
)


class ModelValidationTests(TestCase):
    def setUp(self):
        self.club_a = Team.objects.create(
            name="Arsenal",
            slug="arsenal-men",
            category=Team.CATEGORY_CLUB,
            gender=Team.GENDER_MEN,
            country="England",
            division="Premier League",
            strength=Decimal("5.0"),
        )
        self.club_b = Team.objects.create(
            name="Chelsea",
            slug="chelsea-men",
            category=Team.CATEGORY_CLUB,
            gender=Team.GENDER_MEN,
            country="England",
            division="Premier League",
            strength=Decimal("4.5"),
        )
        self.country_a = Team.objects.create(
            name="Brazil",
            slug="brazil-men",
            category=Team.CATEGORY_COUNTRY,
            gender=Team.GENDER_MEN,
            country="International Men",
            division="Men's National",
            strength=Decimal("5.0"),
        )
        self.prefs = UserPreferences.objects.create()
        self.batch = GenerationBatch.objects.create(
            preferences=self.prefs,
            browser_session_id="sess1",
            requested_count=2,
            generated_count=2,
        )

    def test_club_vs_country_rejected_by_model(self):
        with self.assertRaises(ValidationError):
            GeneratedMatch.objects.create(
                batch=self.batch,
                home_team=self.club_a,
                away_team=self.country_a,
            )

        with self.assertRaises(ValidationError):
            GeneratedMatch.objects.create(
                batch=self.batch,
                home_team=self.country_a,
                away_team=self.club_a,
            )

    def test_self_match_rejected(self):
        with self.assertRaises(ValidationError):
            GeneratedMatch.objects.create(
                batch=self.batch,
                home_team=self.club_a,
                away_team=self.club_a,
            )

    def test_duplicate_and_reversed_pair_rejected_in_same_batch(self):
        GeneratedMatch.objects.create(
            batch=self.batch,
            home_team=self.club_a,
            away_team=self.club_b,
        )
        with self.assertRaises((ValidationError, IntegrityError)):
            GeneratedMatch.objects.create(
                batch=self.batch,
                home_team=self.club_b,
                away_team=self.club_a,
            )

    def test_excluded_pairing_normalizes_order_and_rejects_mixed_category(self):
        # Larger ID passed first still normalizes so team_low_id < team_high_id
        excl = ExcludedPairing.objects.create(
            preferences=self.prefs,
            team_low=self.club_b,
            team_high=self.club_a,
            browser_session_id="sess1",
        )
        self.assertLess(excl.team_low_id, excl.team_high_id)

        with self.assertRaises(ValidationError):
            ExcludedPairing.objects.create(
                preferences=self.prefs,
                team_low=self.club_a,
                team_high=self.country_a,
                browser_session_id="sess1",
            )

    def test_weekly_featured_match_rejects_club_vs_country(self):
        with self.assertRaises(ValidationError):
            WeeklyFeaturedMatch.objects.create(
                week_key="2026-W47",
                home_team=self.club_a,
                away_team=self.country_a,
            )

    def test_historical_match_preserved_when_teams_renamed_or_deleted(self):
        match = GeneratedMatch.objects.create(
            batch=self.batch,
            home_team=self.club_a,
            away_team=self.club_b,
        )
        self.assertEqual(match.home_team_name, "Arsenal")
        self.assertEqual(match.away_team_name, "Chelsea")

        # Rename & re-rate club_a, delete club_b completely
        self.club_a.name = "Arsenal FC"
        self.club_a.strength = Decimal("4.5")
        self.club_a.save()
        self.club_b.delete()

        match.refresh_from_db()
        self.assertIsNone(match.away_team)
        self.assertEqual(match.home_display["name"], "Arsenal")
        self.assertEqual(match.home_display["strength"], "5.0")
        self.assertEqual(match.away_display["name"], "Chelsea")
        self.assertEqual(match.away_display["strength"], "4.5")
