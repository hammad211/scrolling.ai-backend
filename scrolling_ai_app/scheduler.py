from django_celery_beat.models import PeriodicTask, CrontabSchedule
import json

def schedule_post(campaign_id, hour, minute):
    schedule, _ = CrontabSchedule.objects.get_or_create(hour=hour, minute=minute)
    PeriodicTask.objects.create(
        crontab=schedule,
        name=f"Post video for campaign {campaign_id} at {hour}:{minute}",
        task="scrolling_ai_app.tasks.post_video",
        args=json.dumps([campaign_id])
    )
