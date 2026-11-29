"""Linking candidate models storing top-k ranked matches and score breakdowns."""

from __future__ import annotations

from django.db import models


class LinkCandidate(models.Model):
    """Ranked candidate activity match with per-signal score breakdown."""

    entry = models.ForeignKey(
        "capture.ProgressEntry",
        on_delete=models.CASCADE,
        related_name="candidates",
    )
    activity = models.ForeignKey(
        "schedule.Activity",
        on_delete=models.CASCADE,
        related_name="link_candidates",
    )
    score = models.FloatField()
    rank = models.PositiveSmallIntegerField()
    breakdown = models.JSONField(default=dict)

    class Meta:
        ordering = ["rank"]
        constraints = [
            models.UniqueConstraint(fields=["entry", "activity"], name="uniq_entry_candidate"),
        ]

    def __str__(self) -> str:
        return f"Entry #{self.entry_id} -> {self.activity.code} ({self.score:.2f})"
