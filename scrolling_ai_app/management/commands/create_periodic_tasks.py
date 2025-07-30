from django.core.management.base import BaseCommand
from django_celery_beat.models import PeriodicTask, IntervalSchedule
import json

class Command(BaseCommand):
    help = 'Create periodic task to run post_video_task every minute'

    def handle(self, *args, **kwargs):
        schedule, _ = IntervalSchedule.objects.get_or_create(
            every=1,
            period=IntervalSchedule.MINUTES
        )

        PeriodicTask.objects.update_or_create(
            name='Run post_video_task every minute',
            defaults={
                'interval': schedule,
                'task': 'scrolling_ai_app.tasks.post_video_task',
                'args': json.dumps([]),
                'enabled': True  # Re-enabled for TikTok posting
            }
        )

        self.stdout.write(self.style.SUCCESS("Global post_video_task enabled - this handles TikTok posting."))
        self.stdout.write(self.style.SUCCESS("Individual campaign tasks are only for campaign management."))
