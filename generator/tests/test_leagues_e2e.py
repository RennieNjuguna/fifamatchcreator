import os
import tempfile
from pathlib import Path

from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.core.management import call_command
from playwright.sync_api import sync_playwright

SCREENSHOT_DIR = Path(tempfile.gettempdir()) / "fifamatchcreator_e2e_leagues"


class LeagueManagementE2ETests(StaticLiveServerTestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"
        super().setUpClass()
        SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
        call_command("seed_teams")

    def test_full_league_lifecycle_desktop_and_mobile_e2e(self):
        page_errors = []
        local_bad_responses = []

        with sync_playwright() as p:
            browser = None
            for launch_kwargs in (
                {"headless": True},
                {"channel": "msedge", "headless": True},
                {"channel": "chrome", "headless": True},
            ):
                try:
                    browser = p.chromium.launch(**launch_kwargs)
                    break
                except Exception:
                    continue
            if browser is None:
                self.skipTest("No Chromium/Edge/Chrome browser binary available for Playwright.")

            context = browser.new_context(viewport={"width": 1440, "height": 900})
            page = context.new_page()

            def track_response(resp):
                if resp.status >= 400 and resp.url.startswith(self.live_server_url):
                    local_bad_responses.append(f"{resp.status} {resp.url}")

            page.on("response", track_response)
            page.on("pageerror", lambda err: page_errors.append(str(err)))

            # 1. Visit Match Generator first to ensure existing page & new Leagues nav work
            page.goto(f"{self.live_server_url}/match-generator", wait_until="networkidle")
            self.assertIn("LEAGUES", page.inner_text("header").upper())

            # 2. Navigate to All Leagues -> Create League
            page.goto(f"{self.live_server_url}/leagues", wait_until="networkidle")
            self.assertIn("LEAGUE MANAGEMENT", page.inner_text("h1").upper())

            page.goto(f"{self.live_server_url}/leagues/create", wait_until="networkidle")
            self.assertFalse(page.evaluate("document.documentElement.scrollWidth > window.innerWidth"))

            # Configure 6-team Men Club Single Round Robin, 4.0-5.0 stars
            page.locator("#league-name-input").fill("E2E Champions League")
            page.locator('#league-min-picker [data-star-val="4.0"]').click()
            page.locator('#league-max-picker [data-star-val="5.0"]').click()
            page.wait_for_timeout(200)
            page.screenshot(path=str(SCREENSHOT_DIR / "league_create_desktop.png"))

            page.locator("#create-league-submit-btn").click()
            page.wait_for_url("**/leagues/*/setup")

            # 3. Stage 2: Randomize 6 teams -> lock 2 -> randomize again -> replace 1 -> test Manual search -> Confirm -> Generate Fixtures
            page.locator("#randomize-teams-btn").click()
            page.wait_for_function(
                "() => document.querySelectorAll('[data-participant-team-id]').length === 6"
            )
            first_team_id = page.locator("[data-participant-team-id]").nth(0).get_attribute("data-participant-team-id")
            second_team_id = page.locator("[data-participant-team-id]").nth(1).get_attribute("data-participant-team-id")
            third_team_id = page.locator("[data-participant-team-id]").nth(2).get_attribute("data-participant-team-id")

            # Lock first two teams
            page.locator(f'[data-action="toggle-lock"][data-team-id="{first_team_id}"]').click()
            page.wait_for_selector(f'[data-action="toggle-lock"][data-team-id="{first_team_id}"][data-locked="true"]')
            page.locator(f'[data-action="toggle-lock"][data-team-id="{second_team_id}"]').click()
            page.wait_for_selector(f'[data-action="toggle-lock"][data-team-id="{second_team_id}"][data-locked="true"]')

            # Randomize again -> locked teams must remain
            page.locator("#randomize-teams-btn").click()
            page.wait_for_timeout(200)
            self.assertEqual(page.locator(f'[data-participant-team-id="{first_team_id}"]').count(), 1)
            self.assertEqual(page.locator(f'[data-participant-team-id="{second_team_id}"]').count(), 1)

            # Replace an unlocked team (nth(2))
            unlocked_tid = page.locator("[data-participant-team-id]").nth(2).get_attribute("data-participant-team-id")
            page.locator(f'[data-action="replace-team"][data-team-id="{unlocked_tid}"]').click()
            page.wait_for_function(
                f"() => !document.querySelector('[data-participant-team-id=\"{unlocked_tid}\"]')"
            )

            # Switch to Manual Selection tab briefly to verify search renders & filters
            page.locator("#tab-manual-btn").click()
            page.wait_for_function(
                "() => document.querySelector('#manual-search-results').children.length > 0"
            )
            page.locator("#manual-team-search").fill("Arsenal")
            page.wait_for_function(
                "() => document.querySelector('#manual-results-count').innerText.trim() === '1 match(es)' "
                "&& document.querySelector('#manual-search-results').innerText.includes('Arsenal')"
            )
            page.screenshot(path=str(SCREENSHOT_DIR / "league_setup_desktop.png"))

            # Confirm Participating Teams and Generate Fixtures (15 fixtures for 6 teams SRR)
            page.locator("#confirm-teams-btn").click()
            page.wait_for_selector("#generate-fixtures-btn:not(.hidden)")
            page.locator("#generate-fixtures-btn").click()
            page.wait_for_url("**/leagues/*")
            page.wait_for_selector("#standings-table")

            self.assertEqual(page.locator(".fixture-row").count(), 15)
            self.assertEqual(page.locator(".round-card").count(), 5)
            self.assertEqual(page.locator("#kpi-total-fixtures").inner_text().strip(), "15")

            # 4. Enter a score on the first fixture -> verify Standings & Overview update immediately
            first_fx_id = page.locator(".fixture-row").first.get_attribute("data-fixture-id")
            page.locator(f'[data-home-score-for="{first_fx_id}"]').fill("3")
            page.locator(f'[data-away-score-for="{first_fx_id}"]').fill("1")
            page.locator(f'[data-save-result-id="{first_fx_id}"]').click()
            page.wait_for_function(
                "() => document.querySelector('#kpi-completed-matches').innerText.trim() === '1'"
            )
            self.assertEqual(page.locator("#kpi-total-goals").inner_text().strip(), "4")
            self.assertEqual(page.locator("#kpi-remaining-matches").inner_text().strip(), "14")
            page.screenshot(path=str(SCREENSHOT_DIR / "league_dashboard_desktop.png"))

            # Edit result -> 2-2 draw -> total goals still 4, points update to 1 each
            page.locator(f'[data-home-score-for="{first_fx_id}"]').fill("2")
            page.locator(f'[data-away-score-for="{first_fx_id}"]').fill("2")
            page.locator(f'[data-save-result-id="{first_fx_id}"]').click()
            page.wait_for_function(
                f"() => document.querySelector('[data-fixture-id=\"{first_fx_id}\"]').innerText.includes('2 - 2')"
            )

            # Clear/delete result -> back to 0 completed
            page.locator(f'[data-delete-result-id="{first_fx_id}"]').click()
            page.wait_for_function(
                "() => document.querySelector('#kpi-completed-matches').innerText.trim() === '0'"
            )

            # Re-enter a score on Round 1 and Round 2 for a team to verify multi-match Form direction & latest highlight
            page.locator(f'[data-home-score-for="{first_fx_id}"]').fill("4")
            page.locator(f'[data-away-score-for="{first_fx_id}"]').fill("0")
            page.locator(f'[data-save-result-id="{first_fx_id}"]').click()
            page.wait_for_function(
                "() => document.querySelector('#kpi-completed-matches').innerText.trim() === '1'"
            )
            r2_first_fx_id = page.locator('.round-card[data-round-number="2"] .fixture-row').first.get_attribute("data-fixture-id")
            page.locator(f'[data-home-score-for="{r2_first_fx_id}"]').fill("1")
            page.locator(f'[data-away-score-for="{r2_first_fx_id}"]').fill("2")
            page.locator(f'[data-save-result-id="{r2_first_fx_id}"]').click()
            page.wait_for_function(
                "() => document.querySelector('#kpi-completed-matches').innerText.trim() === '2'"
            )
            self.assertGreaterEqual(page.locator('#standings-tbody [data-form-latest="true"]').count(), 2)
            page.screenshot(path=str(SCREENSHOT_DIR / "league_dashboard_form_desktop.png"))
            page.locator("#standings-tbody [data-inspect-team-id]").first.click()
            self.assertIn("4 - 0", page.locator("#team-performance-body").inner_text())

            # While incomplete, Podium & Roasts section remains hidden
            self.assertTrue(page.locator("#sec-finale").evaluate("el => el.classList.contains('hidden')"))

            # Complete all remaining 13 fixtures to trigger the Season Complete Podium, Celebration & Roasts
            all_fx_ids = page.locator(".fixture-row").evaluate_all(
                "els => els.map(e => ({id: e.getAttribute('data-fixture-id'), status: e.getAttribute('data-status')}))"
            )
            completed_so_far = 2
            for item in all_fx_ids:
                if item["status"] == "completed":
                    continue
                fid = item["id"]
                page.locator(f'[data-home-score-for="{fid}"]').fill("2")
                page.locator(f'[data-away-score-for="{fid}"]').fill("0")
                page.locator(f'[data-save-result-id="{fid}"]').click()
                completed_so_far += 1
                page.wait_for_function(
                    f"() => document.querySelector('#kpi-completed-matches').innerText.trim() === '{completed_so_far}'"
                )

            page.wait_for_selector("#sec-finale:not(.hidden)")
            self.assertEqual(page.locator("#sec-finale .podium-slot").count(), 3)
            self.assertGreaterEqual(page.locator("#sec-finale .roast-card").count(), 2)
            self.assertIn("LEAGUE CHAMPIONS!", page.locator("#sec-finale").inner_text().upper())
            page.locator("#replay-celebration-btn").click()
            page.evaluate("document.querySelector('#sec-finale').scrollIntoView()")
            page.wait_for_timeout(150)
            page.screenshot(path=str(SCREENSHOT_DIR / "league_finale_podium_desktop.png"))

            # 5. Test mobile responsiveness (390x844 and 360x640) with zero horizontal overflow
            dashboard_url = page.url
            for vw, vh in ((390, 844), (360, 640)):
                page.set_viewport_size({"width": vw, "height": vh})
                for url in (
                    f"{self.live_server_url}/leagues",
                    f"{self.live_server_url}/leagues/create",
                    dashboard_url,
                ):
                    page.goto(url, wait_until="networkidle")
                    self.assertFalse(
                        page.evaluate("document.documentElement.scrollWidth > window.innerWidth"),
                        f"Horizontal overflow at {vw}x{vh} on {url}",
                    )
            page.set_viewport_size({"width": 390, "height": 844})
            page.goto(dashboard_url, wait_until="networkidle")
            page.screenshot(path=str(SCREENSHOT_DIR / "league_dashboard_mobile.png"))

            # Verify public share page works in a fresh incognito context without edit controls
            share_url = page.locator("#league-dashboard-root").get_attribute("data-share-url")
            anon_ctx = browser.new_context(viewport={"width": 1280, "height": 800})
            anon_page = anon_ctx.new_page()
            anon_page.on("response", track_response)
            anon_page.on("pageerror", lambda err: page_errors.append(str(err)))
            anon_page.goto(share_url, wait_until="networkidle")
            self.assertIn("PUBLIC READ-ONLY VIEW", anon_page.inner_text("main").upper())
            self.assertEqual(anon_page.locator("[data-save-result-id]").count(), 0)
            self.assertEqual(anon_page.locator("#sec-finale .podium-slot").count(), 3)
            anon_ctx.close()

            context.close()
            browser.close()

        self.assertEqual(local_bad_responses, [], f"Bad HTTP responses: {local_bad_responses}")
        self.assertEqual(page_errors, [], f"Uncaught page errors: {page_errors}")
