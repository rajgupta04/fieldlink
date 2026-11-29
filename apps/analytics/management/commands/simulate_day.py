"""Inject a live batch of synthetic daily site updates for demo walkthroughs."""

from __future__ import annotations

from datetime import date

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from apps.capture.models import ProgressEntry
from apps.linking.service import process_progress_entry
from apps.schedule.models import Project

SIMULATED_UPDATES = [
    "Laid 65m 300mm DI pipe near ch 3+050, slow due to rock strata",
    "DI pipe jnt 6 nos completed at ch 2+900",
    "tr. exc. 135 m3 near ch 5+300",
    "Backfilled 180 cum in section 1 near ch 1+400",
    "Installed 90 near 4+200",
]


class Command(BaseCommand):
    help = "Simulate one day of incoming field updates and run linking."

    def handle(self, *args, **options):
        project = Project.objects.first()
        if not project:
            raise CommandError("No project found. Run `python manage.py seed_demo` first.")

        User = get_user_model()
        engineer, _ = User.objects.get_or_create(
            username="site_engineer",
            defaults={"first_name": "Rohan", "last_name": "Patil"},
        )
        as_of = date.fromisoformat(getattr(settings, "DEMO_AS_OF_DATE", date.today().isoformat()))

        auto_cnt = 0
        pending_cnt = 0
        for raw_text in SIMULATED_UPDATES:
            entry = ProgressEntry.objects.create(
                project=project,
                submitted_by=engineer,
                report_date=as_of,
                raw_text=raw_text,
            )
            process_progress_entry(entry, use_llm=False)
            if entry.link_status == ProgressEntry.LinkStatus.AUTO:
                auto_cnt += 1
            else:
                pending_cnt += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Simulated {len(SIMULATED_UPDATES)} updates on {as_of}: "
                f"{auto_cnt} auto-linked, {pending_cnt} queued for review."
            )
        )
