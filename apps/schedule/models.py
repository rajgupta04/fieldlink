"""Schedule domain models: Project, WBSNode, Activity, Dependency."""

from __future__ import annotations

from decimal import Decimal

from django.db import models
from django.db.models import F, Q, Sum
from django.db.models.functions import Coalesce


class Project(models.Model):
    """Top-level infrastructure project (e.g. water pipeline or road)."""

    class ProjectType(models.TextChoices):
        PIPELINE = "pipeline", "Water Pipeline"
        ROAD = "road", "Road / Highway"

    name = models.CharField(max_length=200)
    project_type = models.CharField(
        max_length=50,
        choices=ProjectType.choices,
        default=ProjectType.PIPELINE,
    )
    start_date = models.DateField()
    end_date = models.DateField()
    total_length_m = models.PositiveIntegerField(default=8000)

    class Meta:
        ordering = ["id"]

    def __str__(self) -> str:
        return self.name


class WBSNode(models.Model):
    """Hierarchical Work Breakdown Structure node (sections/zones)."""

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="wbs")
    parent = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="children",
    )
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=200)

    class Meta:
        ordering = ["code"]
        constraints = [
            models.UniqueConstraint(fields=["project", "code"], name="uniq_wbs_code"),
        ]

    def __str__(self) -> str:
        return f"{self.code} - {self.name}"


class ActivityQuerySet(models.QuerySet):
    """Custom queryset keeping actual_qty derived from linked ProgressEntry rows."""

    def with_actual_qty(self) -> ActivityQuerySet:
        return self.annotate(
            actual_qty=Coalesce(
                Sum(
                    "entries__quantity",
                    filter=Q(entries__link_status__in=["auto", "confirmed"]),
                ),
                Decimal("0.00"),
            )
        )


class Activity(models.Model):
    """Baseline schedule activity with planned window, quantity, and chainage bounds."""

    class WorkType(models.TextChoices):
        SURVEY = "survey", "Survey & Marking"
        EXCAVATION = "excavation", "Trench Excavation"
        BEDDING = "bedding", "Sand Bedding"
        LAYING = "laying", "Pipe Laying"
        JOINTING = "jointing", "Jointing & Welding"
        HYDROTEST = "hydrotest", "Hydrostatic Testing"
        BACKFILL = "backfill", "Backfilling"
        RESTORATION = "restoration", "Surface Restoration"
        OTHER = "other", "Other / Milestone"

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="activities")
    wbs = models.ForeignKey(WBSNode, on_delete=models.PROTECT, related_name="activities")
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=200)
    work_type = models.CharField(max_length=20, choices=WorkType.choices, default=WorkType.OTHER)
    unit = models.CharField(max_length=10)
    planned_qty = models.DecimalField(max_digits=12, decimal_places=2)
    weight = models.DecimalField(max_digits=12, decimal_places=2)
    planned_start = models.DateField()
    planned_finish = models.DateField()
    start_chainage_m = models.PositiveIntegerField(null=True, blank=True)
    end_chainage_m = models.PositiveIntegerField(null=True, blank=True)

    objects = ActivityQuerySet.as_manager()

    class Meta:
        ordering = ["planned_start", "code"]
        verbose_name_plural = "Activities"
        constraints = [
            models.UniqueConstraint(fields=["project", "code"], name="uniq_activity_code"),
            models.CheckConstraint(
                condition=Q(planned_finish__gte=F("planned_start")),
                name="finish_after_start",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.code}: {self.name}"

    @property
    def chainage_label(self) -> str:
        if self.start_chainage_m is None or self.end_chainage_m is None:
            return "Project-wide"
        return (
            f"{self.start_chainage_m // 1000}+{self.start_chainage_m % 1000:03d}"
            f" – {self.end_chainage_m // 1000}+{self.end_chainage_m % 1000:03d}"
        )


class Dependency(models.Model):
    """Finish-to-Start schedule dependency between two activities."""

    predecessor = models.ForeignKey(Activity, on_delete=models.CASCADE, related_name="succ_links")
    successor = models.ForeignKey(Activity, on_delete=models.CASCADE, related_name="pred_links")
    lag_days = models.IntegerField(default=0)

    class Meta:
        verbose_name_plural = "Dependencies"
        constraints = [
            models.UniqueConstraint(
                fields=["predecessor", "successor"],
                name="uniq_dependency_pair",
            ),
            models.CheckConstraint(
                condition=~Q(predecessor=F("successor")),
                name="no_self_dependency",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.predecessor.code} -> {self.successor.code} (+{self.lag_days}d)"
