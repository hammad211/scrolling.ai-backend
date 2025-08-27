"""
Management command to set up periodic tasks for rate limit management
"""

from django.core.management.base import BaseCommand
from django_celery_beat.models import PeriodicTask, IntervalSchedule
from django.utils import timezone


class Command(BaseCommand):
    help = 'Set up periodic tasks for TikTok rate limit management'

    def handle(self, *args, **options):
        self.stdout.write('Setting up rate limit management tasks...')
        
        # Create interval schedules
        interval_5_minutes, created = IntervalSchedule.objects.get_or_create(
            every=5,
            period=IntervalSchedule.MINUTES,
        )
        
        interval_15_minutes, created = IntervalSchedule.objects.get_or_create(
            every=15,
            period=IntervalSchedule.MINUTES,
        )
        
        interval_1_hour, created = IntervalSchedule.objects.get_or_create(
            every=1,
            period=IntervalSchedule.HOURS,
        )
        
        # Rate limit cleanup task (every 15 minutes)
        cleanup_task, created = PeriodicTask.objects.get_or_create(
            name='Cleanup Rate Limits',
            defaults={
                'task': 'scrolling_ai_app.distributed_tasks.cleanup_rate_limits_task',
                'interval': interval_15_minutes,
                'enabled': True,
                'description': 'Clean up expired rate limits and reset daily counters'
            }
        )
        
        if created:
            self.stdout.write(
                self.style.SUCCESS('✅ Created rate limit cleanup task (every 15 minutes)')
            )
        else:
            self.stdout.write(
                self.style.WARNING('⚠️ Rate limit cleanup task already exists')
            )
        
        # System health check with rate limit monitoring (every 5 minutes)
        health_task, created = PeriodicTask.objects.get_or_create(
            name='System Health Check with Rate Limits',
            defaults={
                'task': 'scrolling_ai_app.distributed_tasks.check_system_resources_task',
                'interval': interval_5_minutes,
                'enabled': True,
                'description': 'Monitor system resources and rate limit status'
            }
        )
        
        if created:
            self.stdout.write(
                self.style.SUCCESS('✅ Created system health check task (every 5 minutes)')
            )
        else:
            self.stdout.write(
                self.style.WARNING('⚠️ System health check task already exists')
            )
        
        # Queue monitoring with rate limit awareness (every 15 minutes)
        queue_task, created = PeriodicTask.objects.get_or_create(
            name='Queue Monitoring with Rate Limits',
            defaults={
                'task': 'scrolling_ai_app.distributed_tasks.monitor_queue_status_task',
                'interval': interval_15_minutes,
                'enabled': True,
                'description': 'Monitor queue performance and rate limit impact'
            }
        )
        
        if created:
            self.stdout.write(
                self.style.SUCCESS('✅ Created queue monitoring task (every 15 minutes)')
            )
        else:
            self.stdout.write(
                self.style.WARNING('⚠️ Queue monitoring task already exists')
            )
        
        self.stdout.write(
            self.style.SUCCESS('🎉 Rate limit management tasks setup completed!')
        )
        
        # Display current periodic tasks
        self.stdout.write('\n📋 Current periodic tasks:')
        for task in PeriodicTask.objects.filter(enabled=True):
            self.stdout.write(f'   • {task.name}: {task.task} ({task.interval})') 