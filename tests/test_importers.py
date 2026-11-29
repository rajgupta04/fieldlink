"""Tests for schedule CSV/XML importers and dependency cycle detection."""

from datetime import date

import pytest

from apps.schedule.importers import (
    ScheduleImportError,
    import_msproject_xml,
    import_schedule_csv,
)
from apps.schedule.models import Activity, Dependency, Project


@pytest.mark.django_db
def test_csv_import_and_cycle_rejection():
    project = Project.objects.create(
        name="Test Pipe",
        project_type="pipeline",
        start_date=date(2026, 6, 1),
        end_date=date(2026, 8, 30),
        total_length_m=1000,
    )
    sched_csv = (
        "wbs_code,wbs_name,parent_wbs,code,name,work_type,unit,planned_qty,weight,planned_start,planned_finish,start_chainage_m,end_chainage_m\n"
        "W1,Sec 1,,A1,Excavation,excavation,m3,500,500,2026-06-01,2026-06-15,0,1000\n"
        "W1,Sec 1,,A2,Laying,laying,m,1000,1000,2026-06-16,2026-06-30,0,1000\n"
    )
    deps_csv = "predecessor_code,successor_code,lag_days\nA1,A2,0\n"

    res = import_schedule_csv(project, sched_csv, deps_file=deps_csv)
    assert res.activities_created == 2
    assert res.dependencies_created == 1
    assert Activity.objects.filter(project=project).count() == 2
    assert Dependency.objects.count() == 1

    # Dependency cycle must fail and roll back
    cyclic_deps = "predecessor_code,successor_code,lag_days\nA2,A1,0\n"
    with pytest.raises(ScheduleImportError, match="cycle"):
        import_schedule_csv(project, sched_csv, deps_file=cyclic_deps)


@pytest.mark.django_db
def test_msproject_xml_import():
    project = Project.objects.create(
        name="XML Project",
        project_type="pipeline",
        start_date=date(2026, 6, 1),
        end_date=date(2026, 7, 30),
        total_length_m=500,
    )
    xml_data = """<?xml version="1.0" encoding="UTF-8"?>
    <Project>
      <Tasks>
        <Task><UID>0</UID><Name>Root</Name><Summary>1</Summary></Task>
        <Task><UID>1</UID><Name>Trenching</Name><Start>2026-06-01T08:00:00</Start><Finish>2026-06-10T17:00:00</Finish></Task>
        <Task><UID>2</UID><Name>Pipe Laying</Name><Start>2026-06-11T08:00:00</Start><Finish>2026-06-20T17:00:00</Finish>
          <PredecessorLink><PredecessorUID>1</PredecessorUID></PredecessorLink>
        </Task>
      </Tasks>
    </Project>"""
    res = import_msproject_xml(project, xml_data)
    assert res.activities_created == 2
    assert res.dependencies_created == 1
