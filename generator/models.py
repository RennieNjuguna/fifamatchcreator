import uuid
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q


def compute_team_initials(name: str) -> str:
    """Compute concise 2-character fallback initials matching the reference UI."""
    words = [part for part in (name or "").replace(".", " ").replace("-", " ").split() if part]
    if not words:
        return "?"
    if len(words) == 1:
        return words[0][:2].upper()
    return (words[0][0] + words[1][0]).upper()


def build_star_states(strength: Decimal):
    """Return a 5-item list of 'full', 'half', or 'empty' for template/JSON rendering."""
    value = float(strength)
    states = []
    for idx in range(1, 6):
        if value >= idx:
            states.append("full")
        elif value >= idx - 0.5:
            states.append("half")
        else:
            states.append("empty")
    return states


class Team(models.Model):
    CATEGORY_CLUB = "club"
    CATEGORY_COUNTRY = "country"
    CATEGORY_CHOICES = [
        (CATEGORY_CLUB, "Club"),
        (CATEGORY_COUNTRY, "Country"),
    ]

    GENDER_MEN = "men"
    GENDER_WOMEN = "women"
    GENDER_CHOICES = [
        (GENDER_MEN, "Men"),
        (GENDER_WOMEN, "Women"),
    ]

    name = models.CharField(max_length=120)
    slug = models.SlugField(max_length=140, unique=True)
    category = models.CharField(max_length=10, choices=CATEGORY_CHOICES, db_index=True)
    gender = models.CharField(max_length=10, choices=GENDER_CHOICES, db_index=True)
    country = models.CharField(max_length=80, db_index=True)
    division = models.CharField(max_length=80, db_index=True)
    overall_rating = models.PositiveSmallIntegerField(null=True, blank=True)
    strength = models.DecimalField(max_digits=2, decimal_places=1, db_index=True)
    logo_url = models.CharField(max_length=500, blank=True, default="")
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ["gender", "country", "division", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["name", "gender", "division"],
                name="unique_team_name_gender_division",
            ),
        ]

    def __str__(self):
        return f"{self.name} ({self.get_gender_display()} · {self.get_category_display()})"

    def clean(self):
        super().clean()
        if self.strength < Decimal("0.5") or self.strength > Decimal("5.0"):
            raise ValidationError({"strength": "Strength must be between 0.5 and 5.0."})
        if (self.strength * 2) % 1 != 0:
            raise ValidationError({"strength": "Strength must be in 0.5 increments."})

    @property
    def initials(self) -> str:
        return compute_team_initials(self.name)

    @property
    def gender_label(self) -> str:
        return "Men's team" if self.gender == self.GENDER_MEN else "Women's team"

    @property
    def category_label(self) -> str:
        return "Club" if self.category == self.CATEGORY_CLUB else "Country"

    @property
    def star_states(self):
        return build_star_states(self.strength)

    def to_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "slug": self.slug,
            "category": self.category,
            "category_label": self.category_label,
            "gender": self.gender,
            "gender_label": self.gender_label,
            "country": self.country,
            "division": self.division,
            "overall_rating": self.overall_rating,
            "strength": f"{self.strength:.1f}",
            "logo": self.logo_url,
            "initials": self.initials,
            "stars": self.star_states,
        }


class UserPreferences(models.Model):
    TEAM_TYPE_ALL = "all"
    TEAM_TYPE_CLUB = "club"
    TEAM_TYPE_COUNTRY = "country"
    TEAM_TYPE_CHOICES = [
        (TEAM_TYPE_ALL, "All"),
        (TEAM_TYPE_CLUB, "Club"),
        (TEAM_TYPE_COUNTRY, "Country"),
    ]

    GENDER_FILTER_MEN = "men"
    GENDER_FILTER_WOMEN = "women"
    GENDER_FILTER_MIXED = "mixed"
    GENDER_FILTER_CHOICES = [
        (GENDER_FILTER_MEN, "Men"),
        (GENDER_FILTER_WOMEN, "Women"),
        (GENDER_FILTER_MIXED, "Mixed"),
    ]

    visitor_id = models.UUIDField(unique=True, default=uuid.uuid4, db_index=True)
    exclude_previous_matches = models.BooleanField(default=False)
    exclude_played_teams = models.BooleanField(default=False)
    preferred_gender = models.CharField(
        max_length=10, choices=GENDER_FILTER_CHOICES, default=GENDER_FILTER_MEN
    )
    preferred_team_type = models.CharField(
        max_length=10, choices=TEAM_TYPE_CHOICES, default=TEAM_TYPE_ALL
    )
    preferred_min_strength = models.DecimalField(
        max_digits=2, decimal_places=1, default=Decimal("0.5")
    )
    preferred_max_strength = models.DecimalField(
        max_digits=2, decimal_places=1, default=Decimal("5.0")
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "User preferences"

    def __str__(self):
        return (
            f"Visitor {str(self.visitor_id)[:8]} "
            f"(pairings={self.exclude_previous_matches}, teams={self.exclude_played_teams})"
        )


class GenerationBatch(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    preferences = models.ForeignKey(
        UserPreferences, on_delete=models.CASCADE, related_name="batches"
    )
    browser_session_id = models.CharField(max_length=64, db_index=True)
    requested_count = models.PositiveIntegerField(default=1)
    generated_count = models.PositiveIntegerField(default=0)
    team_type_filter = models.CharField(max_length=10, default=UserPreferences.TEAM_TYPE_ALL)
    gender_filter = models.CharField(max_length=10, default=UserPreferences.GENDER_FILTER_MEN)
    country_filter = models.CharField(max_length=80, blank=True, default="")
    division_filter = models.CharField(max_length=80, blank=True, default="")
    min_strength = models.DecimalField(max_digits=2, decimal_places=1, default=Decimal("0.5"))
    max_strength = models.DecimalField(max_digits=2, decimal_places=1, default=Decimal("5.0"))
    exclude_enabled = models.BooleanField(default=False)
    exclude_teams_enabled = models.BooleanField(default=False)
    locked_home_team = models.ForeignKey(
        Team, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name_plural = "Generation batches"

    def __str__(self):
        return f"Batch {self.short_code} ({self.generated_count} matches)"

    @property
    def short_code(self) -> str:
        return self.id.hex[:8].upper()


class GeneratedMatch(models.Model):
    STATUS_GENERATED = "generated"
    STATUS_SHUFFLED = "shuffled"
    STATUS_CHOICES = [
        (STATUS_GENERATED, "Generated"),
        (STATUS_SHUFFLED, "Shuffled"),
    ]

    batch = models.ForeignKey(
        GenerationBatch, on_delete=models.CASCADE, related_name="matches"
    )
    home_team = models.ForeignKey(
        Team, null=True, blank=True, on_delete=models.SET_NULL, related_name="home_matches"
    )
    away_team = models.ForeignKey(
        Team, null=True, blank=True, on_delete=models.SET_NULL, related_name="away_matches"
    )
    # Historical snapshots preserve match records even when teams are removed, renamed, or re-rated
    home_team_name = models.CharField(max_length=120, blank=True, default="")
    home_team_category = models.CharField(max_length=10, blank=True, default="")
    home_team_gender = models.CharField(max_length=10, blank=True, default="")
    home_team_country = models.CharField(max_length=80, blank=True, default="")
    home_team_division = models.CharField(max_length=80, blank=True, default="")
    home_team_strength = models.DecimalField(max_digits=2, decimal_places=1, null=True, blank=True)
    home_team_logo_url = models.CharField(max_length=500, blank=True, default="")

    away_team_name = models.CharField(max_length=120, blank=True, default="")
    away_team_category = models.CharField(max_length=10, blank=True, default="")
    away_team_gender = models.CharField(max_length=10, blank=True, default="")
    away_team_country = models.CharField(max_length=80, blank=True, default="")
    away_team_division = models.CharField(max_length=80, blank=True, default="")
    away_team_strength = models.DecimalField(max_digits=2, decimal_places=1, null=True, blank=True)
    away_team_logo_url = models.CharField(max_length=500, blank=True, default="")

    pair_key = models.CharField(max_length=40, db_index=True)
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default=STATUS_GENERATED
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "id"]
        verbose_name_plural = "Generated matches"
        constraints = [
            models.CheckConstraint(
                check=Q(home_team__isnull=True)
                | Q(away_team__isnull=True)
                | ~Q(home_team=F("away_team")),
                name="distinct_home_away_teams",
            ),
            models.UniqueConstraint(
                fields=["batch", "pair_key"],
                name="unique_pair_per_batch",
            ),
        ]

    @staticmethod
    def build_pair_key(home_id: int, away_id: int) -> str:
        low, high = (home_id, away_id) if home_id < away_id else (away_id, home_id)
        return f"{low}:{high}"

    def populate_team_snapshots(self):
        if self.home_team_id and not self.home_team_name:
            t = self.home_team
            self.home_team_name = t.name
            self.home_team_category = t.category
            self.home_team_gender = t.gender
            self.home_team_country = t.country
            self.home_team_division = t.division
            self.home_team_strength = t.strength
            self.home_team_logo_url = t.logo_url
        if self.away_team_id and not self.away_team_name:
            t = self.away_team
            self.away_team_name = t.name
            self.away_team_category = t.category
            self.away_team_gender = t.gender
            self.away_team_country = t.country
            self.away_team_division = t.division
            self.away_team_strength = t.strength
            self.away_team_logo_url = t.logo_url

    def _display_side(self, side: str) -> dict:
        team = self.home_team if side == "home" else self.away_team
        name = getattr(self, f"{side}_team_name") or (team.name if team else "Archived Team")
        category = getattr(self, f"{side}_team_category") or (team.category if team else "club")
        gender = getattr(self, f"{side}_team_gender") or (team.gender if team else "men")
        country = getattr(self, f"{side}_team_country") or (team.country if team else "—")
        division = getattr(self, f"{side}_team_division") or (team.division if team else "—")
        strength = getattr(self, f"{side}_team_strength")
        if strength is None:
            strength = team.strength if team else Decimal("3.0")
        logo_url = getattr(self, f"{side}_team_logo_url") or (team.logo_url if team else "")
        return {
            "name": name,
            "category": category,
            "category_label": "Club" if category == Team.CATEGORY_CLUB else "Country",
            "gender": gender,
            "gender_label": "Men's team" if gender == Team.GENDER_MEN else "Women's team",
            "country": country,
            "division": division,
            "strength": f"{strength:.1f}",
            "logo_url": logo_url,
            "initials": compute_team_initials(name),
        }

    @property
    def home_display(self) -> dict:
        return self._display_side("home")

    @property
    def away_display(self) -> dict:
        return self._display_side("away")

    def clean(self):
        super().clean()
        self.populate_team_snapshots()
        if self.home_team_id and self.away_team_id:
            if self.home_team_id == self.away_team_id:
                raise ValidationError("Home team and away team must be distinct.")
            if self.home_team.category != self.away_team.category:
                raise ValidationError(
                    f"Invalid team-type pairing: {self.home_team.category_label} vs "
                    f"{self.away_team.category_label} is never allowed."
                )
            self.pair_key = self.build_pair_key(self.home_team_id, self.away_team_id)
        else:
            if not self.home_team_name or not self.away_team_name:
                raise ValidationError("Both home and away teams (or historical snapshots) are required.")
            if (
                self.home_team_category
                and self.away_team_category
                and self.home_team_category != self.away_team_category
            ):
                raise ValidationError("Invalid team-type pairing: Club vs Country is never allowed.")

    def save(self, *args, **kwargs):
        self.populate_team_snapshots()
        if self.home_team_id and self.away_team_id:
            self.pair_key = self.build_pair_key(self.home_team_id, self.away_team_id)
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.home_display['name']} vs {self.away_display['name']}"


class ExcludedPairing(models.Model):
    preferences = models.ForeignKey(
        UserPreferences, on_delete=models.CASCADE, related_name="excluded_pairings"
    )
    team_low = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="+")
    team_high = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="+")
    browser_session_id = models.CharField(max_length=64, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["preferences", "team_low", "team_high"],
                name="unique_visitor_excluded_pairing",
            ),
            models.CheckConstraint(
                check=Q(team_low__lt=F("team_high")),
                name="ordered_excluded_pair",
            ),
        ]

    def clean(self):
        super().clean()
        if not self.team_low_id or not self.team_high_id:
            raise ValidationError("Both teams are required.")
        if self.team_low_id >= self.team_high_id:
            raise ValidationError("team_low_id must be strictly less than team_high_id.")
        if self.team_low.category != self.team_high.category:
            raise ValidationError("Excluded pairings must share the same team category.")

    def save(self, *args, **kwargs):
        if self.team_low_id and self.team_high_id and self.team_low_id > self.team_high_id:
            self.team_low_id, self.team_high_id = self.team_high_id, self.team_low_id
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.team_low.name} vs {self.team_high.name}"


class ExcludedTeam(models.Model):
    preferences = models.ForeignKey(
        UserPreferences, on_delete=models.CASCADE, related_name="excluded_teams"
    )
    team = models.ForeignKey(
        Team, on_delete=models.CASCADE, related_name="excluded_for_visitors"
    )
    browser_session_id = models.CharField(max_length=64, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["preferences", "team"],
                name="unique_visitor_excluded_team",
            ),
        ]

    def __str__(self):
        return f"Excluded team: {self.team.name}"


class WeeklyFeaturedMatch(models.Model):
    week_key = models.CharField(max_length=20, unique=True)
    home_team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="+")
    away_team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name_plural = "Weekly featured matches"

    def clean(self):
        super().clean()
        if self.home_team_id == self.away_team_id:
            raise ValidationError("Home and away teams must be distinct.")
        if self.home_team.category != self.away_team.category:
            raise ValidationError("Featured match cannot mix Club and Country.")

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"[{self.week_key}] {self.home_team.name} vs {self.away_team.name}"
