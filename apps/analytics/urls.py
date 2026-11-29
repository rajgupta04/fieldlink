"""URL routes for analytics dashboard and JSON/HTMX endpoints."""

from django.urls import path

from . import views

app_name = "analytics"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("api/analytics/s-curve/", views.s_curve_json, name="s_curve_json"),
    path("api/analytics/gantt/", views.gantt_json, name="gantt_json"),
    path("api/analytics/delays/", views.delays_endpoint, name="delays"),
    path(
        "api/analytics/activity/<int:activity_id>/",
        views.activity_detail_json,
        name="activity_detail",
    ),
    path("demo/simulate-day/", views.simulate_day_view, name="simulate_day"),
]
