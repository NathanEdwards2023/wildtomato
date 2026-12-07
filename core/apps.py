from django.apps import AppConfig


class CoreConfig(AppConfig):
    name = "core"

    def ready(self):
        from django.db.models.signals import post_migrate
        from .roles import create_role_groups

        post_migrate.connect(
            create_role_groups,
            sender=self,
            dispatch_uid="core.create_role_groups",
        )

