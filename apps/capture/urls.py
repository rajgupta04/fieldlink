"""URL routes for capture app."""

from django.urls import path

from . import views

app_name = "capture"

urlpatterns = [
    path("entries/", views.entry_list, name="entry_list"),
    path("entries/new/", views.entry_create, name="entry_create"),
    path("entries/<int:entry_id>/link/", views.entry_link, name="entry_link"),
]
