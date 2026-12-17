from django.apps import AppConfig


class CoreConfig(AppConfig):
    name = "core"

    def ready(self):
        from django.db.models.signals import post_migrate
        from .demo_users import create_demo_users
        from .roles import create_role_groups

        post_migrate.connect(
            create_role_groups,
            sender=self,
            dispatch_uid="core.create_role_groups",
        )
        # After the groups, so the demo users can be put in them.
        post_migrate.connect(
            create_demo_users,
            sender=self,
            dispatch_uid="core.create_demo_users",
        )

