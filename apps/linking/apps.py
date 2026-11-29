from django.apps import AppConfig
from django.conf import settings


class LinkingConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.linking"

    def ready(self) -> None:
        if getattr(settings, "USE_EMBEDDINGS", False):
            from .embeddings import get_embedder

            get_embedder()
