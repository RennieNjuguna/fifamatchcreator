import json
from decimal import Decimal

from django.core.management import call_command
from django.test import Client, TestCase
from django.urls import reverse

from generator.models import ExcludedPairing, ExcludedTeam, Team, UserPreferences
from generator.services.identity import SESSION_COOKIE_NAME, VISITOR_COOKIE_NAME


class ViewsIntegrationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_teams")

    def test_fc27_seeded_dataset_counts_ratings_and_pages_render(self):
        self.assertEqual(Team.objects.filter(is_active=True).count(), 838)
        self.assertEqual(Team.objects.filter(is_active=True, category=Team.CATEGORY_CLUB).count(), 769)
        self.assertEqual(Team.objects.filter(is_active=True, category=Team.CATEGORY_COUNTRY).count(), 69)

        # Verify specific EA FC 27 clubs, additions, and star ratings
        self.assertEqual(Team.objects.get(slug="arsenal-men").strength, Decimal("5.0"))
        self.assertEqual(Team.objects.get(slug="manchester-city-men").strength, Decimal("5.0"))
        self.assertEqual(Team.objects.get(slug="manchester-united-men").strength, Decimal("4.5"))
        self.assertEqual(Team.objects.get(slug="america-men").strength, Decimal("3.5"))
        self.assertEqual(Team.objects.get(slug="pachuca-men").strength, Decimal("3.0"))
        self.assertEqual(Team.objects.get(slug="santos-laguna-men").strength, Decimal("2.5"))
        self.assertEqual(Team.objects.get(slug="atlante-men").strength, Decimal("2.0"))
        self.assertEqual(Team.objects.get(slug="boston-legacy-fc-women").division, "NWSL")
        self.assertEqual(Team.objects.get(slug="india-men").strength, Decimal("1.0"))

        for url_name in ("match_generator", "match_of_the_week", "teams_list", "match_history", "terms", "privacy_policy", "cookies"):
            resp = self.client.get(reverse(url_name))
            self.assertEqual(resp.status_code, 200)

        arsenal = Team.objects.get(slug="arsenal-men")
        resp_detail = self.client.get(reverse("team_detail", kwargs={"slug": arsenal.slug}))
        self.assertEqual(resp_detail.status_code, 200)
        self.assertContains(resp_detail, "Generate a match with Arsenal")

    def test_filter_api_cascading_options_includes_fc27_leagues(self):
        resp_mx = self.client.get("/api/filters/?gender=men&team_type=club&country=Mexico")
        self.assertEqual(resp_mx.status_code, 200)
        data_mx = resp_mx.json()
        self.assertEqual(data_mx["auto_division"], "Liga BBVA MX")

        resp_men = self.client.get("/api/filters/?gender=men&team_type=club&country=England")
        data_men = resp_men.json()
        self.assertIn("Premier League", data_men["divisions"])
        self.assertFalse(data_men["division_disabled"])

    def test_api_star_rating_strict_enforcement_and_team_exclusion_across_sessions(self):
        client = Client()
        # Generate with 3.0 to 3.5 stars and exclude_played_teams=True
        r1 = client.post(
            "/api/generate/",
            data=json.dumps({
                "gender": "men",
                "team_type": "club",
                "min_strength": "3.0",
                "max_strength": "3.5",
                "country": "Mexico",
                "count": 3,
                "exclude_previous": False,
                "exclude_played_teams": True,
            }),
            content_type="application/json",
        )
        d1 = r1.json()
        self.assertTrue(d1["success"])
        self.assertEqual(d1["generated_count"], 3)

        used_team_ids = set()
        for m in d1["matches"]:
            self.assertIn(Decimal(m["home"]["strength"]), {Decimal("3.0"), Decimal("3.5")})
            self.assertIn(Decimal(m["away"]["strength"]), {Decimal("3.0"), Decimal("3.5")})
            used_team_ids.add(m["home"]["id"])
            used_team_ids.add(m["away"]["id"])
        self.assertEqual(len(used_team_ids), 6)

        visitor_cookie = client.cookies[VISITOR_COOKIE_NAME].value

        # Simulate browser close & reopen with persistent visitor cookie
        client2 = Client()
        client2.cookies[VISITOR_COOKIE_NAME] = visitor_cookie

        prefs = UserPreferences.objects.get(visitor_id=visitor_cookie)
        self.assertTrue(prefs.exclude_played_teams)

        # In Mexico Liga BBVA MX, 13 clubs are 3.0–3.5★; 6 played -> 7 remain (max 3 disjoint matches!)
        r2 = client2.post(
            "/api/generate/",
            data=json.dumps({
                "gender": "men",
                "team_type": "club",
                "min_strength": "3.0",
                "max_strength": "3.5",
                "country": "Mexico",
                "count": 5,
                "exclude_played_teams": True,
            }),
            content_type="application/json",
        )
        d2 = r2.json()
        self.assertTrue(d2["success"])
        self.assertTrue(d2["partial"])
        self.assertEqual(d2["generated_count"], 3)
        for m in d2["matches"]:
            self.assertNotIn(m["home"]["id"], used_team_ids)
            self.assertNotIn(m["away"]["id"], used_team_ids)
            self.assertIn(Decimal(m["home"]["strength"]), {Decimal("3.0"), Decimal("3.5")})
            self.assertIn(Decimal(m["away"]["strength"]), {Decimal("3.0"), Decimal("3.5")})

        # Now only 1 unplayed 3.0–3.5★ club left in Mexico -> 0 matches possible!
        r3 = client2.post(
            "/api/generate/",
            data=json.dumps({
                "gender": "men",
                "team_type": "club",
                "min_strength": "3.0",
                "max_strength": "3.5",
                "country": "Mexico",
                "count": 1,
                "exclude_played_teams": True,
            }),
            content_type="application/json",
        )
        d3 = r3.json()
        self.assertFalse(d3["success"])
        self.assertEqual(d3["generated_count"], 0)
        self.assertIn("3.0–3.5", d3["error_message"])

    def test_unified_exclusion_api_enforces_both_pairing_and_played_team_filtering(self):
        client = Client()
        # Even if an old/cached client sends exclude_previous=True and exclude_played_teams=False,
        # the API must treat exclusion as unified and exclude all played teams too.
        r1 = client.post(
            "/api/generate/",
            data=json.dumps({
                "gender": "men",
                "team_type": "club",
                "min_strength": "5.0",
                "max_strength": "5.0",
                "country": "England",
                "division": "Premier League",
                "count": 1,
                "exclude_previous": True,
                "exclude_played_teams": False,
            }),
            content_type="application/json",
        )
        d1 = r1.json()
        self.assertTrue(d1["success"])
        self.assertTrue(d1["exclude_previous"])
        self.assertTrue(d1["exclude_played_teams"])
        played_ids = {d1["matches"][0]["home"]["id"], d1["matches"][0]["away"]["id"]}
        self.assertEqual(len(played_ids), 2)

        visitor_cookie = client.cookies[VISITOR_COOKIE_NAME].value
        prefs = UserPreferences.objects.get(visitor_id=visitor_cookie)
        self.assertTrue(prefs.exclude_previous_matches)
        self.assertTrue(prefs.exclude_played_teams)

        # Only 3 5.0-star Premier League teams exist -> 1 remains unplayed -> 0 valid matches!
        r2 = client.post(
            "/api/generate/",
            data=json.dumps({
                "gender": "men",
                "team_type": "club",
                "min_strength": "5.0",
                "max_strength": "5.0",
                "country": "England",
                "division": "Premier League",
                "count": 1,
                "exclude_previous": True,
                "exclude_played_teams": False,
            }),
            content_type="application/json",
        )
        d2 = r2.json()
        self.assertFalse(d2["success"])
        self.assertEqual(d2["generated_count"], 0)

        # Updating via /api/preferences/ keeps both fields synchronized and templates render cache-busted JS
        pref_off = client.post(
            "/api/preferences/",
            data=json.dumps({"exclude_previous": False}),
            content_type="application/json",
        ).json()
        self.assertFalse(pref_off["exclude_previous_matches"])
        self.assertFalse(pref_off["exclude_played_teams"])

        pref_on = client.post(
            "/api/preferences/",
            data=json.dumps({"exclude_previous": True}),
            content_type="application/json",
        ).json()
        self.assertTrue(pref_on["exclude_previous_matches"])
        self.assertTrue(pref_on["exclude_played_teams"])

        gen_html = client.get("/match-generator")
        self.assertContains(gen_html, "match_generator.js?v=20261212c")
        self.assertNotContains(gen_html, "exclude-played-teams-toggle")
        self.assertNotContains(gen_html, "shuffle-match-btn")
        hist_html = client.get("/match-history")
        self.assertContains(hist_html, "match_history.js?v=20261212c")
        self.assertNotContains(hist_html, "history-exclude-teams-toggle")
        self.assertContains(hist_html, "reset-history-btn")
        self.assertNotContains(hist_html, "reset-exclusions-btn")
        self.assertNotContains(hist_html, "clear-history-btn")

        # Unified /api/history/reset/ clears both history and exclusion lists while keeping toggle on
        reset_resp = client.post("/api/history/reset/", content_type="application/json").json()
        self.assertTrue(reset_resp["success"])
        self.assertEqual(reset_resp["total_matches"], 0)
        self.assertEqual(reset_resp["excluded_pairings_count"], 0)
        self.assertEqual(reset_resp["excluded_teams_count"], 0)
        self.assertTrue(reset_resp["exclude_previous_matches"])
        self.assertTrue(reset_resp["exclude_played_teams"])
