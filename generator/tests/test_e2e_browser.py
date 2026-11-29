import os
from pathlib import Path

from django.core.management import call_command
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from playwright.sync_api import sync_playwright

SCREENSHOT_DIR = Path(
    r"C:\Users\user\.gemini\antigravity\brain\c4c057f0-0f3d-4022-a6f0-dbc87ae9ba9e\scratch\e2e_shots_fc27"
)


class EndToEndBrowserTests(StaticLiveServerTestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"
        super().setUpClass()
        SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
        call_command("seed_teams")

    def test_fc27_star_ratings_and_team_exclusions_e2e(self):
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

            # 1. Verify FC 27 Branding & Layout
            page.goto(f"{self.live_server_url}/match-generator", wait_until="networkidle")
            self.assertIn("EA SPORTS FC 27 GENERATOR", page.inner_text("h1").upper())
            self.assertFalse(page.evaluate("document.documentElement.scrollWidth > window.innerWidth"))
            page.screenshot(path=str(SCREENSHOT_DIR / "desktop_fc27_initial.png"))

            # 2. Star-rating range 3.0 to 3.5 -> strictly 3.0 or 3.5 teams only (never 4.0)
            page.locator('[data-team-type-option="club"]').click()
            page.locator('#min-strength-picker [data-star-val="3.0"]').click()
            page.locator('#max-strength-picker [data-star-val="3.5"]').click()
            page.wait_for_timeout(150)
            page.locator("#match-count-input").fill("10")
            page.locator("#generate-match-btn").click()
            page.wait_for_function(
                "() => document.querySelectorAll('#match-display-area .animate-reveal').length === 20"
            )
            rating_texts = page.locator("#match-display-area .tabular-nums").all_inner_texts()
            self.assertEqual(len(rating_texts), 20)
            for rt in rating_texts:
                self.assertIn(rt.strip(), {"3.0", "3.5"})

            # 3. Verify Exclude Played Teams prevents played teams from returning
            # Narrow to England -> EFL Championship at 4.0-4.5 (West Ham 4.0, Ipswich? Let's use England -> Premier League 5.0-5.0: Arsenal, Man City, Liverpool = 3 teams -> max 1 disjoint match!)
            page.locator('#min-strength-picker [data-star-val="5.0"]').click()
            page.locator('#max-strength-picker [data-star-val="5.0"]').click()
            page.wait_for_timeout(150)
            page.locator("#country-select").select_option("England")
            page.wait_for_function("() => !document.querySelector('#division-select').disabled")
            page.locator("#division-select").select_option("Premier League")
            page.locator("label[for='exclude-played-teams-toggle']").click()
            page.wait_for_timeout(150)

            page.locator("#match-count-input").fill("3")
            page.locator("#generate-match-btn").click()
            page.wait_for_selector("#generator-info:not(.hidden)")
            page.wait_for_function(
                "() => Array.from(document.querySelectorAll('#match-display-area img')).every(i => i.complete)"
            )
            # 3 five-star EPL teams -> max 1 disjoint match possible (1 team left over!)
            self.assertIn("1 of 3", page.locator("#generator-info").inner_text())
            page.evaluate("window.scrollTo(0, 0)")
            page.screenshot(path=str(SCREENSHOT_DIR / "desktop_fc27_match.png"))

            # Clicking again -> only 1 unplayed 5.0 EPL team remains -> 0 eligible matches!
            page.locator("#match-count-input").fill("1")
            page.locator("#generate-match-btn").click()
            page.wait_for_selector("#generator-error:not(.hidden)")
            self.assertIn("Exclude Played Teams", page.locator("#generator-error").inner_text())

            # 4. Reload and simulate closing/reopening browser
            page.reload(wait_until="networkidle")
            self.assertTrue(page.locator("#exclude-played-teams-toggle").is_checked())

            persistent_cookies = [c for c in context.cookies() if c["name"] == "fmc_visitor_id"]
            self.assertEqual(len(persistent_cookies), 1)
            context.close()

            context2 = browser.new_context(viewport={"width": 1440, "height": 900})
            context2.add_cookies(persistent_cookies)
            page2 = context2.new_page()
            page2.on("response", track_response)
            page2.on("pageerror", lambda err: page_errors.append(str(err)))

            page2.goto(f"{self.live_server_url}/match-generator", wait_until="networkidle")
            self.assertTrue(page2.locator("#exclude-played-teams-toggle").is_checked())

            # Generate 1 Country vs Country match in new session
            page2.locator('[data-team-type-option="country"]').click()
            page2.locator("#generate-match-btn").click()
            page2.wait_for_function(
                "() => document.querySelector('#match-display-area').innerText.toUpperCase().includes('COUNTRY')"
            )

            # 5. Match History shows Current Session, Previous Session, Excluded Pairings, Excluded Teams
            page2.goto(f"{self.live_server_url}/match-history", wait_until="networkidle")
            hist_text = page2.inner_text("main").upper()
            self.assertIn("CURRENT SESSION", hist_text)
            self.assertIn("PREVIOUS SESSION", hist_text)
            self.assertGreater(int(page2.locator("#stat-excluded-teams").inner_text()), 0)
            page2.screenshot(path=str(SCREENSHOT_DIR / "desktop_fc27_history.png"))

            # Reset exclusions preserves match history
            total_before_reset = int(page2.locator("#stat-total-matches").inner_text())
            page2.locator("#reset-exclusions-btn").click()
            page2.wait_for_function(
                "() => document.querySelector('#stat-excluded-teams').innerText === '0' && document.querySelector('#stat-excluded-pairings').innerText === '0'"
            )
            self.assertEqual(int(page2.locator("#stat-total-matches").inner_text()), total_before_reset)

            # Clear match history preserves both exclusion toggles
            page2.locator("#clear-history-btn").click()
            page2.wait_for_function("() => document.querySelector('#stat-total-matches').innerText === '0'")
            self.assertTrue(page2.locator("#history-exclude-teams-toggle").is_checked())

            # 6. Check /teams (FC 27 database count = 838) and Mobile layout
            page2.goto(f"{self.live_server_url}/teams", wait_until="networkidle")
            self.assertIn("838 teams from the EA Sports FC 27 database", page2.inner_text("main"))

            page2.set_viewport_size({"width": 390, "height": 844})
            page2.goto(f"{self.live_server_url}/match-generator", wait_until="networkidle")
            self.assertFalse(page2.evaluate("document.documentElement.scrollWidth > window.innerWidth"))
            page2.screenshot(path=str(SCREENSHOT_DIR / "mobile_fc27_generator.png"))

            context2.close()
            browser.close()

        self.assertEqual(local_bad_responses, [], f"Bad local HTTP responses: {local_bad_responses}")
        self.assertEqual(page_errors, [], f"Uncaught page errors: {page_errors}")
