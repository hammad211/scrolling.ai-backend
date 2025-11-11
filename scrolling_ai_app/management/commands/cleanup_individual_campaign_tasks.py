from django.core.management.base import BaseCommand
from django_celery_beat.models import PeriodicTask
from scrolling_ai_app.models import Campaigns

class Command(BaseCommand):
    help = 'Clean up individual campaign posting tasks to prevent double posting conflicts'

    def handle(self, *args, **kwargs):
        self.stdout.write(self.style.SUCCESS("🧹 Cleaning up individual campaign posting tasks..."))
        
        # Find all individual campaign posting tasks
        individual_tasks = PeriodicTask.objects.filter(
            name__startswith="Post video for campaign"
        )
        
        if individual_tasks.exists():
            count = individual_tasks.count()
            self.stdout.write(f"Found {count} individual campaign posting tasks to clean up")
            
            # List the tasks before deletion
            for task in individual_tasks:
                self.stdout.write(f"  - {task.name}")
            
            # Delete the tasks
            individual_tasks.delete()
            self.stdout.write(self.style.SUCCESS(f"✅ Cleaned up {count} individual campaign posting tasks"))
        else:
            self.stdout.write(self.style.SUCCESS("ℹ️ No individual campaign posting tasks found"))
        
        # Also clean up any tasks that might be using the deprecated post_video task
        deprecated_tasks = PeriodicTask.objects.filter(
            task="scrolling_ai_app.tasks.post_video"
        )
        
        if deprecated_tasks.exists():
            count = deprecated_tasks.count()
            self.stdout.write(f"Found {count} deprecated post_video tasks to clean up")
            
            for task in deprecated_tasks:
                self.stdout.write(f"  - {task.name}")
            
            deprecated_tasks.delete()
            self.stdout.write(self.style.SUCCESS(f"✅ Cleaned up {count} deprecated post_video tasks"))
        else:
            self.stdout.write(self.style.SUCCESS("ℹ️ No deprecated post_video tasks found"))
        
        # Verify that the bulk posting task is still active
        bulk_task = PeriodicTask.objects.filter(
            name="Run TikTok posting task every minute"
        ).first()
        
        if bulk_task and bulk_task.enabled:
            self.stdout.write(self.style.SUCCESS("✅ Bulk posting task is active and enabled"))
        else:
            self.stdout.write(self.style.WARNING("⚠️ Bulk posting task is not active or enabled"))
        
        self.stdout.write(self.style.SUCCESS("🎯 Individual campaign task cleanup completed!"))
        self.stdout.write(self.style.SUCCESS("📋 Summary:"))
        self.stdout.write(self.style.SUCCESS("   - Individual campaign posting tasks have been removed"))
        self.stdout.write(self.style.SUCCESS("   - All posting is now handled by the bulk posting system"))
        self.stdout.write(self.style.SUCCESS("   - This prevents double posting conflicts"))
        self.stdout.write(self.style.SUCCESS("   - Video generation and posting are now properly coordinated"))