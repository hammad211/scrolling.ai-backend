"""
Management command to clean up duplicate periodic tasks
"""

from django.core.management.base import BaseCommand
from django_celery_beat.models import PeriodicTask


class Command(BaseCommand):
    help = 'Clean up duplicate periodic tasks'

    def handle(self, *args, **options):
        self.stdout.write('Cleaning up duplicate periodic tasks...')
        
        # Define tasks to keep (the newer ones with better names)
        tasks_to_keep = [
            'System Health Check with Rate Limits',
            'Queue Monitoring with Rate Limits',
            'Cleanup Rate Limits',
            'Run campaign coordination every 30 minutes (Fixed)',
        ]
        
        # Define tasks to remove (the older duplicates)
        tasks_to_remove = [
            'Run system health check every 5 minutes',
            'Run queue monitoring every 15 minutes',
            'Run resource monitoring every 10 minutes',
            'Run cleanup task every hour',
            'Run campaign coordination every 30 minutes',  # The old broken one
        ]
        
        removed_count = 0
        
        for task_name in tasks_to_remove:
            try:
                task = PeriodicTask.objects.filter(name=task_name).first()
                if task:
                    task.delete()
                    self.stdout.write(
                        self.style.SUCCESS(f'✅ Removed duplicate task: {task_name}')
                    )
                    removed_count += 1
                else:
                    self.stdout.write(
                        self.style.WARNING(f'⚠️ Task not found: {task_name}')
                    )
            except Exception as e:
                self.stdout.write(
                    self.style.ERROR(f'❌ Error removing task {task_name}: {str(e)}')
                )
        
        self.stdout.write(
            self.style.SUCCESS(f'🎉 Cleanup completed: {removed_count} duplicate tasks removed')
        )
        
        # Display remaining tasks
        self.stdout.write('\n📋 Remaining periodic tasks:')
        for task in PeriodicTask.objects.filter(enabled=True).order_by('name'):
            self.stdout.write(f'   • {task.name}: {task.task}') 