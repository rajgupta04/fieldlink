"""Field update capture models."""

from __future__ import annotations

from django.conf import settings
from django.db import models


class ProgressEntry(models.Model):
    """A single daily site update captured from text/form/photo."""

    class LinkStatus(models.TextChoices):
        PENDING = "pending", "Pending Review"
        AUTO = "auto", "Auto-Linked"
        CONFIRMED = "confirmed", "Confirmed"
        REJECTED = "rejected", "Rejected"

    project = models.ForeignKey(
        "schedule.Project",
        on_delete=models.CASCADE,
        related_name="entries",
    )
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="progress_entries",
    )
    report_date = models.DateField()
    raw_text = models.TextField()
    photo = models.ImageField(upload_to="entries/%Y/%m/", blank=True)

    # Extractor audit trail
    extracted = models.JSONField(default=dict, blank=True)
    extraction_method = models.CharField(max_length=10, blank=True)

    # Credited values (editable on human review without losing raw extracted JSON)
    quantity = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    unit = models.CharField(max_length=10, blank=True)

    activity = models.ForeignKey(
        "schedule.Activity",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="entries",
    )
    link_status = models.CharField(
        max_length=10,
        choices=LinkStatus.choices,
        default=LinkStatus.PENDING,
    )
    link_confidence = models.FloatField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-report_date", "-created_at"]
        verbose_name_plural = "Progress entries"

    def __str__(self) -> str:
        return f"[{self.report_date}] {self.raw_text[:50]}"
