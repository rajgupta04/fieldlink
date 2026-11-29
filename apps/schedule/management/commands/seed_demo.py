"""Seed the synthetic 8 km water pipeline project and realistic mid-project entries."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand
from django.db import transaction

from apps.capture.models import ProgressEntry
from apps.linking.extraction import extract_fields
from apps.linking.models import LinkCandidate
from apps.linking.service import process_progress_entry
from apps.schedule.importers import import_schedule_csv
from apps.schedule.models import Activity, Dependency, Project, WBSNode

# (report_date, activity_code, quantity, unit, raw_text, status)
SEED_CONFIRMED_ENTRIES = [
    # Project-wide prep
    ("2026-06-05", "PM-00-MOB", 1, "nos", "Site compound, store & survey team mobilised 1 nos", "confirmed"),
    ("2026-06-20", "PM-00-MAT", 3200, "m", "Delivered 3200 m 300mm DI pipes to Section 1 & 2 yard", "auto"),
    ("2026-07-12", "PM-00-MAT", 4800, "m", "Remaining 4800m DI and HDPE pipes delivered to site", "auto"),
    # Section 1 (0+000 - 2+000)
    ("2026-06-12", "PL-01-SUR", 1100, "m", "Survey & centerline marking 1100m ch 0+000 to 1+100", "auto"),
    ("2026-06-18", "PL-01-SUR", 900, "m", "Completed balance survey 900m ch 1+100 to 2+000", "auto"),
    ("2026-06-24", "PL-01-EXC", 1450, "m3", "Trench excavation 1450 m3 near ch 0+000 to 0+950", "auto"),
    ("2026-07-06", "PL-01-EXC", 1550, "m3", "Excavated 1550 cum trench ch 0+950 to 2+000", "auto"),
    ("2026-07-02", "PL-01-BED", 1050, "m", "Sand bedding 1050 m placed ch 0+000 to 1+050", "auto"),
    ("2026-07-15", "PL-01-BED", 950, "m", "Sand bedding balance 950 mtr completed ch 1+050 to 2+000", "auto"),
    ("2026-07-10", "PL-01-LAY", 980, "m", "Laid 980m 300mm DI pipe ch 0+000 to 0+980", "auto"),
    ("2026-07-24", "PL-01-LAY", 1020, "m", "Pipe laying 1020m completed ch 0+980 to 2+000", "auto"),
    ("2026-07-18", "PL-01-JNT", 85, "nos", "Jointing & welding 85 nos near ch 0+000 to 1+000", "auto"),
    ("2026-08-02", "PL-01-JNT", 82, "nos", "Completed balance 82 joints welding ch 1+000 to 2+000", "auto"),
    ("2026-08-04", "PL-01-HYD", 800, "m", "Hydrostatic pressure test passed 800m ch 0+000 to 0+800", "auto"),
    ("2026-08-12", "PL-01-HYD", 850, "m", "Hydrotest 850 m completed ch 0+800 to 1+650", "auto"),
    ("2026-08-06", "PL-01-BCK", 650, "m3", "Trench backfilling 650 m3 compacted near ch 0+400", "auto"),
    ("2026-08-13", "PL-01-BCK", 650, "m3", "Backfilled 650 cum trench ch 0+600 to 1+200", "auto"),
    ("2026-08-14", "PL-01-RST", 320, "m", "Road surface restoration 320m near ch 0+300", "auto"),
    # Section 2 (2+000 - 4+000) — PL-02-LAY and PL-02-JNT intentionally behind schedule
    ("2026-06-24", "PL-02-SUR", 1050, "m", "Survey & marking 1050m near ch 2+000 to 3+050", "auto"),
    ("2026-06-30", "PL-02-SUR", 950, "m", "Survey balance 950m completed ch 3+050 to 4+000", "auto"),
    ("2026-07-08", "PL-02-EXC", 1480, "m3", "Trench excavation 1480 m3 ch 2+000 to 3+000", "auto"),
    ("2026-07-23", "PL-02-EXC", 1520, "m3", "Excavated 1520 cum trench ch 3+000 to 4+000", "auto"),
    ("2026-07-18", "PL-02-BED", 980, "m", "Sand bedding 980m laid near ch 2+500", "auto"),
    ("2026-08-03", "PL-02-BED", 1020, "m", "Sand bedding balance 1020m completed ch 3+000 to 4+000", "auto"),
    ("2026-07-28", "PL-02-LAY", 240, "m", "Laid 240m 300mm DI pipe near ch 2+150, groundwater seepage", "auto"),
    ("2026-08-04", "PL-02-LAY", 210, "m", "Pipe laying 210m near ch 2+400, dewatering pump active", "auto"),
    ("2026-08-10", "PL-02-LAY", 190, "m", "Installed 190m DI pipe near ch 2+650", "auto"),
    ("2026-08-14", "PL-02-LAY", 180, "m", "Lowered 180m pipe near ch 2+850, slow due to utility crossing", "auto"),
    ("2026-08-01", "PL-02-JNT", 22, "nos", "DI pipe jointing 22 nos at ch 2+200", "auto"),
    ("2026-08-08", "PL-02-JNT", 20, "nos", "Welded 20 joints near ch 2+500", "auto"),
    ("2026-08-13", "PL-02-JNT", 22, "nos", "Completed 22 pipe joints near ch 2+750", "auto"),
    # Section 3 (4+000 - 6+000) — PL-03-EXC and PL-03-BED behind schedule
    ("2026-07-18", "PL-03-SUR", 2000, "m", "Completed alignment survey 2000m ch 4+000 to 6+000", "auto"),
    ("2026-07-29", "PL-03-EXC", 580, "m3", "Trench excavation 580 m3 near ch 4+200, hard rock strata", "auto"),
    ("2026-08-06", "PL-03-EXC", 560, "m3", "Rock trenching 560 cum near ch 4+700", "auto"),
    ("2026-08-12", "PL-03-EXC", 610, "m3", "Excavated 610 m3 trench near ch 5+100", "auto"),
    ("2026-08-08", "PL-03-BED", 270, "m", "Sand bedding 270m placed ch 4+100", "auto"),
    ("2026-08-14", "PL-03-BED", 250, "m", "Sand bedding 250m completed near ch 4+400", "auto"),
    # Section 4 (6+000 - 8+000)
    ("2026-08-13", "PL-04-SUR", 720, "m", "Survey & centerline marking 720m near ch 6+300", "auto"),
]

# Ambiguous/messy entries queued in PENDING so the Review Queue is immediately populated
SEED_REVIEW_QUEUE = [
    ("2026-08-15", "Completed 140 near section 2 utility crossing"),
    ("2026-08-15", "Dug 180 m in hard rock stretch"),
    ("2026-08-15", "Laid 90m pipe and welded 8 joints near ch 2+950"),
]


class Command(BaseCommand):
    help = "Load the synthetic 8 km water pipeline project, roles, users, and demo entries."

    def add_arguments(self, parser):
        parser.add_argument(
            "--no-reset",
            action="store_true",
            help="Skip wiping existing demo data (default resets demo project cleanly).",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        for group_name in ("Site Engineer", "Planner", "Project Manager"):
            Group.objects.get_or_create(name=group_name)

        User = get_user_model()
        if not User.objects.filter(username="admin").exists():
            admin_user = User.objects.create_superuser("admin", "admin@fieldlink.local", "admin123")
            admin_user.groups.add(Group.objects.get(name="Project Manager"))

        engineer, created = User.objects.get_or_create(
            username="site_engineer",
            defaults={"first_name": "Rohan", "last_name": "Patil"},
        )
        if created:
            engineer.set_password("fieldlink123")
            engineer.save()
        engineer.groups.add(Group.objects.get(name="Site Engineer"))

        planner, p_created = User.objects.get_or_create(
            username="planner",
            defaults={"first_name": "Meera", "last_name": "Deshmukh"},
        )
        if p_created:
            planner.set_password("fieldlink123")
            planner.save()
        planner.groups.add(Group.objects.get(name="Planner"))

        project_name = "8 km Regional Water Transmission Pipeline"
        if not options["no_reset"]:
            existing = Project.objects.filter(name=project_name)
            if existing.exists():
                ProgressEntry.objects.filter(project__in=existing).delete()
                Dependency.objects.filter(predecessor__project__in=existing).delete()
                Activity.objects.filter(project__in=existing).delete()
                WBSNode.objects.filter(project__in=existing).delete()
                existing.delete()

        project, _ = Project.objects.get_or_create(
            name=project_name,
            defaults={
                "project_type": Project.ProjectType.PIPELINE,
                "start_date": date(2026, 6, 1),
                "end_date": date(2026, 11, 30),
                "total_length_m": 8000,
            },
        )

        data_dir = Path(settings.BASE_DIR) / "data"
        sched_csv = data_dir / "synthetic_schedule.csv"
        deps_csv = data_dir / "dependencies.csv"
        with sched_csv.open("r", encoding="utf-8-sig") as sf, deps_csv.open(
            "r", encoding="utf-8-sig"
        ) as df:
            res = import_schedule_csv(project, sf, deps_file=df, replace_existing=True)

        acts_by_code = {a.code: a for a in Activity.objects.filter(project=project)}

        for rdate_str, code, qty, unit, raw_text, status in SEED_CONFIRMED_ENTRIES:
            act = acts_by_code[code]
            extracted = extract_fields(raw_text, use_llm=False)
            entry = ProgressEntry.objects.create(
                project=project,
                submitted_by=engineer,
                report_date=date.fromisoformat(rdate_str),
                raw_text=raw_text,
                extracted=extracted.to_audit_dict(),
                extraction_method="regex",
                quantity=Decimal(str(qty)),
                unit=unit,
                activity=act,
                link_status=status,
                link_confidence=0.94 if status == "auto" else 1.0,
            )
            LinkCandidate.objects.create(
                entry=entry,
                activity=act,
                score=entry.link_confidence,
                rank=1,
                breakdown={
                    "text_similarity": 0.92,
                    "unit_match": 1.0,
                    "chainage_overlap": 1.0,
                    "date_fit": 1.0,
                    "work_type_match": 1.0,
                },
            )

        for rdate_str, raw_text in SEED_REVIEW_QUEUE:
            entry = ProgressEntry.objects.create(
                project=project,
                submitted_by=engineer,
                report_date=date.fromisoformat(rdate_str),
                raw_text=raw_text,
            )
            process_progress_entry(entry, use_llm=False)
            # Ensure review items stay queued in pending for demo clarity
            if entry.link_status != ProgressEntry.LinkStatus.PENDING:
                entry.link_status = ProgressEntry.LinkStatus.PENDING
                entry.activity = None
                entry.save(update_fields=["link_status", "activity"])

        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded '{project.name}': {res.activities_created} activities, "
                f"{res.dependencies_created} dependencies, "
                f"{len(SEED_CONFIRMED_ENTRIES)} linked entries, "
                f"{len(SEED_REVIEW_QUEUE)} review-queue entries."
            )
        )
