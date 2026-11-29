"""Integration tests covering RBAC, seed_demo, capture, linking, review, and dashboard APIs."""

import pytest
from django.core.management import call_command
from django.urls import reverse

from apps.capture.models import ProgressEntry
from apps.schedule.models import Activity, Project


@pytest.mark.django_db
def test_end_to_end_seed_capture_review_and_dashboard(client):
    call_command("seed_demo")
    project = Project.objects.first()
    assert project is not None
    assert Activity.objects.filter(project=project).count() == 35

    # Unauthenticated requests to operational routes redirect to login
    assert client.get(reverse("capture:entry_create")).status_code == 302
    assert "/accounts/login/" in client.get(reverse("capture:entry_create")).url
    assert client.get(reverse("capture:entry_list")).status_code == 302
    assert client.get(reverse("schedule:project_list")).status_code == 302

    # Sign in as Site Engineer: allowed to capture updates, blocked from Planner-only actions
    assert client.login(username="site_engineer", password="fieldlink123")
    assert client.get(reverse("schedule:import", args=[project.id])).status_code == 403
    assert client.post(reverse("analytics:simulate_day")).status_code == 403

    # Submit a clear auto-linkable update via POST
    resp = client.post(
        reverse("capture:entry_create"),
        data={
            "project": project.id,
            "report_date": "2026-08-15",
            "raw_text": "Laid 120m 300mm DI pipe near ch 2+400, dewatering ongoing",
        },
    )
    assert resp.status_code == 302
    latest = ProgressEntry.objects.order_by("-id").first()
    assert latest.link_status == ProgressEntry.LinkStatus.AUTO
    assert latest.activity.code == "PL-02-LAY"
    assert float(latest.quantity) == 120.0

    # Submit an ambiguous update -> lands in pending review queue
    client.post(
        reverse("capture:entry_create"),
        data={
            "project": project.id,
            "report_date": "2026-08-15",
            "raw_text": "Completed 95 near site",
        },
    )
    pending = ProgressEntry.objects.filter(link_status=ProgressEntry.LinkStatus.PENDING).first()
    assert pending is not None
    assert pending.candidates.count() >= 1

    # Site Engineer cannot confirm links (403)
    target_act = Activity.objects.get(project=project, code="PL-02-LAY")
    assert (
        client.post(
            reverse("capture:entry_link", args=[pending.id]),
            data={"activity_id": target_act.id, "quantity": "95", "unit": "m"},
        ).status_code
        == 403
    )

    # Switch to Planner role: can confirm links, import schedules, and simulate day
    client.logout()
    assert client.login(username="planner", password="fieldlink123")

    link_resp = client.post(
        reverse("capture:entry_link", args=[pending.id]),
        data={"activity_id": target_act.id, "quantity": "95", "unit": "m"},
    )
    assert link_resp.status_code == 302
    pending.refresh_from_db()
    assert pending.link_status == ProgressEntry.LinkStatus.CONFIRMED
    assert pending.activity_id == target_act.id

    # Verify Dashboard (including AyurVarta-inspired hero & domain selector) & JSON endpoints
    dash_resp = client.get(reverse("analytics:dashboard"))
    assert dash_resp.status_code == 200
    body = dash_resp.content.decode("utf-8")
    assert "Water Pipeline" in body
    assert "Roads" in body
    assert "Buildings" in body
    assert "Bridges" in body
    assert "Metro" in body
    assert "Urban Utilities" in body
    assert "foggy-glass-canvas" in body
    assert "scene-waterpipeline.png" in body
    assert "scene-road.png" in body
    assert "scene-buildings.png" in body

    # Verify subpages share unified theme & scenery banners
    for url in (
        reverse("capture:entry_create"),
        reverse("capture:entry_list"),
        reverse("schedule:project_list"),
        reverse("schedule:activity_list", args=[project.id]),
        reverse("schedule:import", args=[project.id]),
    ):
        page_resp = client.get(url)
        assert page_resp.status_code == 200
        assert "fl-scenery-banner" in page_resp.content.decode("utf-8")

    scurve = client.get(reverse("analytics:s_curve_json"), {"project": project.id})
    assert scurve.status_code == 200
    assert len(scurve.json()["labels"]) > 100

    gantt = client.get(reverse("analytics:gantt_json"), {"project": project.id})
    assert gantt.status_code == 200
    assert len(gantt.json()["tasks"]) == 35

    delays = client.get(reverse("analytics:delays"), {"project": project.id})
    assert delays.status_code == 200
    assert "alerts" in delays.json()

    detail = client.get(reverse("analytics:activity_detail", args=[target_act.id]))
    assert detail.status_code == 200
    assert detail.json()["code"] == "PL-02-LAY"

    # Simulate Day endpoint (Planner allowed)
    sim_resp = client.post(reverse("analytics:simulate_day"))
    assert sim_resp.status_code == 302
