"""Import a schedule CSV/XML and optional dependencies CSV into a Project."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.schedule.importers import (
    ScheduleImportError,
    import_msproject_xml,
    import_schedule_csv,
)
from apps.schedule.models import Project


class Command(BaseCommand):
    help = "Import project schedule (CSV or MS Project XML) and optional dependencies CSV."

    def add_arguments(self, parser):
        parser.add_argument("schedule_path", help="Path to schedule CSV or MS Project XML.")
        parser.add_argument("--deps", help="Optional path to dependencies CSV.", default=None)
        parser.add_argument("--project-name", default="Water Pipeline Project")
        parser.add_argument("--project-type", default="pipeline", choices=["pipeline", "road"])
        parser.add_argument("--start-date", default="2026-06-01")
        parser.add_argument("--end-date", default="2026-11-30")
        parser.add_argument("--length-m", type=int, default=8000)
        parser.add_argument("--replace", action="store_true")

    def handle(self, *args, **options):
        sched_path = Path(options["schedule_path"])
        if not sched_path.exists():
            raise CommandError(f"Schedule file not found: {sched_path}")

        deps_path = Path(options["deps"]) if options["deps"] else None
        if deps_path and not deps_path.exists():
            raise CommandError(f"Dependencies file not found: {deps_path}")

        project, _ = Project.objects.get_or_create(
            name=options["project_name"],
            defaults={
                "project_type": options["project_type"],
                "start_date": date.fromisoformat(options["start_date"]),
                "end_date": date.fromisoformat(options["end_date"]),
                "total_length_m": options["length_m"],
            },
        )

        try:
            if sched_path.suffix.lower() == ".xml":
                with sched_path.open("rb") as fh:
                    res = import_msproject_xml(project, fh)
            else:
                with sched_path.open("r", encoding="utf-8-sig") as sf:
                    if deps_path:
                        with deps_path.open("r", encoding="utf-8-sig") as df:
                            res = import_schedule_csv(
                                project, sf, deps_file=df, replace_existing=options["replace"]
                            )
                    else:
                        res = import_schedule_csv(
                            project, sf, replace_existing=options["replace"]
                        )
        except ScheduleImportError as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write(
            self.style.SUCCESS(
                f"Imported into '{project.name}': "
                f"{res.wbs_created} WBS, {res.activities_created} created, "
                f"{res.activities_updated} updated, {res.dependencies_created} dependencies."
            )
        )
