import json
from decimal import Decimal
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import transaction

from generator.models import Team, WeeklyFeaturedMatch


FIXTURE_PATH = Path(__file__).resolve().parents[2] / "fixtures" / "teams_fc27.json"

FC26_TO_FC27_SLUG_ALIASES = {
    "man-utd-men": "manchester-united-men",
    "spurs-men": "tottenham-hotspur-men",
    "newcastle-utd-men": "newcastle-united-men",
    "nottm-forest-men": "nottingham-forest-men",
    "west-ham-men": "west-ham-united-men",
    "wolves-men": "wolverhampton-wanderers-men",
    "brighton-men": "brighton-hove-albion-men",
    "lombardia-fc-men": "inter-men",
    "latium-men": "lazio-men",
    "bergamo-calcio-men": "atalanta-men",
    "ssc-napoli-men": "napoli-men",
    "as-roma-men": "roma-men",
    "ol-men": "olympique-lyonnais-men",
    "om-men": "olympique-de-marseille-men",
    "paris-sg-men": "paris-saint-germain-men",
    "paris-sg-women": "paris-saint-germain-women",
    "fc-bayern-munchen-men": "bayern-munchen-men",
    "leverkusen-men": "bayer-04-leverkusen-men",
    "mgladbach-men": "borussia-mgladbach-men",
    "frankfurt-men": "eintracht-frankfurt-men",
    "heidenheim-men": "1-fc-heidenheim-1846-men",
    "sv-werder-bremen-men": "werder-bremen-men",
    "union-berlin-men": "1-fc-union-berlin-men",
    "atletic-club-women": "athletic-club-women",
    "athletic-club-men": "athletic-club-de-bilbao-men",
    "celta-men": "rc-celta-de-vigo-men",
    "d-alaves-men": "deportivo-alaves-men",
    "r-oviedo-men": "real-oviedo-men",
    "real-betis-men": "real-betis-balompie-men",
    "sl-benfica-men": "benfica-men",
    "sl-benfica-women": "benfica-women",
    "sc-braga-men": "sporting-de-braga-men",
    "vitoria-sc-men": "vitoria-de-guimaraes-men",
    "ireland-men": "republic-of-ireland-men",
    "manchester-utd-women": "manchester-united-women",
    "spurs-women": "tottenham-hotspur-women",
    "london-city-women": "london-city-lionesses-women",
}


class Command(BaseCommand):
    help = "Seed or update the complete EA Sports FC 27 club and national team database."

    def add_arguments(self, parser):
        parser.add_argument(
            "--refresh",
            action="store_true",
            help="Update existing teams, archive removed FC 26 teams, and apply FC 27 data.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        if not FIXTURE_PATH.exists():
            self.stderr.write(self.style.ERROR(f"Fixture not found: {FIXTURE_PATH}"))
            return

        data = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
        refresh = options["refresh"]
        created_count = 0
        updated_count = 0
        archived_count = 0

        existing_all = list(Team.objects.all())
        existing_by_slug = {t.slug: t for t in existing_all}
        existing_by_ngd = {(t.name, t.gender, t.division): t for t in existing_all}
        existing_by_ncg = {(t.name, t.country, t.gender): t for t in existing_all}
        reverse_aliases = {new_slug: old_slug for old_slug, new_slug in FC26_TO_FC27_SLUG_ALIASES.items()}
        matched_ids = set()

        for item in data:
            slug = item["slug"]
            name = item["name"]
            gender = item["gender"]
            country = item["country"]
            division = item["division"]
            strength = Decimal(str(item["strength"]))
            ovr = item.get("ovr")

            team = None
            for candidate in (
                existing_by_slug.get(slug),
                existing_by_slug.get(reverse_aliases.get(slug, "")),
                existing_by_ngd.get((name, gender, division)),
                existing_by_ncg.get((name, country, gender)),
            ):
                if candidate is not None and candidate.id not in matched_ids:
                    team = candidate
                    break

            if team is not None:
                matched_ids.add(team.id)
                if refresh:
                    team.name = name
                    team.slug = slug
                    team.category = item["category"]
                    team.gender = gender
                    team.country = country
                    team.division = division
                    team.overall_rating = ovr
                    team.strength = strength
                    team.logo_url = item.get("logo_url", "")
                    team.is_active = True
                    team.save()
                    updated_count += 1
                continue

            created_team = Team.objects.create(
                name=name,
                slug=slug,
                category=item["category"],
                gender=gender,
                country=country,
                division=division,
                overall_rating=ovr,
                strength=strength,
                logo_url=item.get("logo_url", ""),
                is_active=True,
            )
            matched_ids.add(created_team.id)
            created_count += 1

        if refresh:
            stale_qs = Team.objects.exclude(id__in=matched_ids).filter(is_active=True)
            archived_count = stale_qs.update(is_active=False)

            for wfm in WeeklyFeaturedMatch.objects.select_related("home_team", "away_team").all():
                if not wfm.home_team.is_active or not wfm.away_team.is_active:
                    active_clubs = list(
                        Team.objects.filter(
                            is_active=True, category=Team.CATEGORY_CLUB, strength__gte=Decimal("4.0")
                        ).order_by("id")[:2]
                    )
                    if len(active_clubs) == 2:
                        wfm.home_team, wfm.away_team = active_clubs
                        wfm.save()

        total = Team.objects.filter(is_active=True).count()
        self.stdout.write(
            self.style.SUCCESS(
                f"FC 27 seed complete: {created_count} created, {updated_count} updated, "
                f"{archived_count} archived, {total} active FC 27 teams."
            )
        )
