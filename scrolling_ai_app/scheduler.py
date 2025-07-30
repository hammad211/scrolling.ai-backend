from django_celery_beat.models import PeriodicTask, CrontabSchedule
import json

def schedule_post(campaign_id, hour, minute):
    """
    Schedule a periodic task for posting videos at a specific time.
    Uses update_or_create to prevent duplicate tasks.
    """
    schedule, _ = CrontabSchedule.objects.get_or_create(hour=hour, minute=minute)
    
    # Create a unique task name to prevent duplicates
    task_name = f"Post video for campaign {campaign_id} at {hour:02d}:{minute:02d}"
    
    # Update or create the task (prevents duplicates)
    PeriodicTask.objects.update_or_create(
        name=task_name,
        defaults={
            'crontab': schedule,
            'task': "scrolling_ai_app.tasks.post_video",
            'args': json.dumps([campaign_id]),
            'enabled': True
        }
    )

def cleanup_campaign_tasks(campaign_id):
    """
    Remove all periodic tasks for a specific campaign.
    Call this before updating campaign intervals.
    """
    # Delete all tasks that match this campaign
    PeriodicTask.objects.filter(
        name__startswith=f"Post video for campaign {campaign_id} at"
    ).delete()
