from django.db import migrations


def backfill_snapshots_and_teams(apps, schema_editor):
    GeneratedMatch = apps.get_model("generator", "GeneratedMatch")
    ExcludedPairing = apps.get_model("generator", "ExcludedPairing")
    ExcludedTeam = apps.get_model("generator", "ExcludedTeam")

    for match in GeneratedMatch.objects.select_related("home_team", "away_team").all():
        updated = False
        if match.home_team and not match.home_team_name:
            t = match.home_team
            match.home_team_name = t.name
            match.home_team_category = t.category
            match.home_team_gender = t.gender
            match.home_team_country = t.country
            match.home_team_division = t.division
            match.home_team_strength = t.strength
            match.home_team_logo_url = t.logo_url
            updated = True
        if match.away_team and not match.away_team_name:
            t = match.away_team
            match.away_team_name = t.name
            match.away_team_category = t.category
            match.away_team_gender = t.gender
            match.away_team_country = t.country
            match.away_team_division = t.division
            match.away_team_strength = t.strength
            match.away_team_logo_url = t.logo_url
            updated = True
        if updated:
            match.save()

    seen = set(ExcludedTeam.objects.values_list("preferences_id", "team_id"))
    to_create = []
    for excl in ExcludedPairing.objects.all():
        for team_id in (excl.team_low_id, excl.team_high_id):
            key = (excl.preferences_id, team_id)
            if key not in seen:
                seen.add(key)
                to_create.append(
                    ExcludedTeam(
                        preferences_id=excl.preferences_id,
                        team_id=team_id,
                        browser_session_id=excl.browser_session_id,
                    )
                )
    if to_create:
        ExcludedTeam.objects.bulk_create(to_create, ignore_conflicts=True)


class Migration(migrations.Migration):

    dependencies = [
        ("generator", "0002_auto_20261128_1017"),
    ]

    operations = [
        migrations.RunPython(backfill_snapshots_and_teams, migrations.RunPython.noop),
    ]
