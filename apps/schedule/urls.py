"""URL routes for schedule app."""

from django.urls import path

from . import views

app_name = "schedule"

urlpatterns = [
    path("projects/", views.project_list, name="project_list"),
    path("projects/<int:project_id>/activities/", views.activity_list, name="activity_list"),
    path("projects/<int:project_id>/import/", views.import_schedule_view, name="import"),
]
