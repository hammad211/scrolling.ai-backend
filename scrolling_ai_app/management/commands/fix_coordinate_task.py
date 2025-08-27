"""
Management command to fix the coordinate_campaign_task periodic task error
"""

from django.core.management.base import BaseCommand
from django_celery_beat.models import PeriodicTask


class Command(BaseCommand):
    help = 'Fix the coordinate_campaign_task periodic task error'

    def handle(self, *args, **options):
        self.stdout.write('Fixing coordinate_campaign_task periodic task...')
        
        try:
            # Find the problematic task
            problematic_task = PeriodicTask.objects.filter(
                name='Run campaign coordination every 30 minutes'
            ).first()
            
            if problematic_task:
                # Update the task to use the correct function
                problematic_task.task = 'scrolling_ai_app.distributed_tasks.coordinate_all_campaigns_task'
                problematic_task.name = 'Run campaign coordination every 30 minutes (Fixed)'
                problematic_task.description = 'Coordinates all pending campaigns every 30 minutes'
                problematic_task.save()
                
                self.stdout.write(
                    self.style.SUCCESS('✅ Fixed coordinate_campaign_task periodic task')
                )
                self.stdout.write(f'   - Updated task: {problematic_task.task}')
                self.stdout.write(f'   - Updated name: {problematic_task.name}')
            else:
                self.stdout.write(
                    self.style.WARNING('⚠️ No problematic task found to fix')
                )
                
        except Exception as e:
            self.stdout.write(
                self.style.ERROR(f'❌ Error fixing task: {str(e)}')
            )
        
        # Display current periodic tasks
        self.stdout.write('\n📋 Current periodic tasks:')
        for task in PeriodicTask.objects.filter(enabled=True):
            self.stdout.write(f'   • {task.name}: {task.task}') 