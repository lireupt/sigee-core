from django.apps import AppConfig
from django.db.models.signals import post_migrate


class UsersConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'users'


    def ready(self):
        import users.profile_creation  # noqa: F401
        import users.site_setup  # noqa: F401
        from users.seed_data.default_courses import seed_default_courses

        def _seed_courses(sender, **kwargs):
            if sender.name != "users":
                return
            seed_default_courses()

        post_migrate.connect(_seed_courses, sender=self)
