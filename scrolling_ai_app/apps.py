from django.apps import AppConfig


class ScrollingAiAppConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'scrolling_ai_app'

    def ready(self):
        # Import tasks to ensure they are registered with Celery
        import scrolling_ai_app.tasks
        import scrolling_ai_app.distributed_tasks
