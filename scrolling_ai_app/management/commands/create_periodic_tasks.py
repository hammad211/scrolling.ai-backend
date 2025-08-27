from django.core.management.base import BaseCommand
from django_celery_beat.models import PeriodicTask, IntervalSchedule
import json

class Command(BaseCommand):
    help = 'Create periodic tasks for the distributed Celery system'

    def handle(self, *args, **kwargs):
        self.stdout.write(self.style.SUCCESS("🎯 Creating periodic tasks for distributed Celery system..."))
        
        # 1. Main TikTok posting task (every minute)
        self.create_tiktok_posting_task()
        
        # 2. System health check task (every 5 minutes)
        self.create_health_check_task()
        
        # 3. System resource monitoring task (every 10 minutes)
        self.create_resource_monitoring_task()
        
        # 4. Queue monitoring task (every 15 minutes)
        self.create_queue_monitoring_task()
        
        # 5. Campaign coordination task (every 30 minutes)
        self.create_campaign_coordination_task()
        
        # 6. Cleanup task (every hour)
        self.create_cleanup_task()
        
        self.stdout.write(self.style.SUCCESS("✅ All periodic tasks created successfully!"))
        self.stdout.write(self.style.SUCCESS("📋 Task Summary:"))
        self.stdout.write(self.style.SUCCESS("   📱 TikTok Posting: Every 1 minute (tiktok_posting queue)"))
        self.stdout.write(self.style.SUCCESS("   🏥 Health Check: Every 5 minutes (default queue)"))
        self.stdout.write(self.style.SUCCESS("   💻 Resource Monitor: Every 10 minutes (default queue)"))
        self.stdout.write(self.style.SUCCESS("   📊 Queue Monitor: Every 15 minutes (scheduler queue)"))
        self.stdout.write(self.style.SUCCESS("   🎯 Campaign Coordination: Every 30 minutes (scheduler queue)"))
        self.stdout.write(self.style.SUCCESS("   🧹 Cleanup: Every 1 hour (file_management queue)"))

    def create_tiktok_posting_task(self):
        """Create the main TikTok posting task that runs every minute"""
        schedule, _ = IntervalSchedule.objects.get_or_create(
            every=1,
            period=IntervalSchedule.MINUTES
        )

        PeriodicTask.objects.update_or_create(
            name='Run TikTok posting task every minute',
            defaults={
                'interval': schedule,
                'task': 'scrolling_ai_app.tasks.post_video_task',
                'args': json.dumps([]),
                'kwargs': json.dumps({}),
                'enabled': True,
                'description': 'Main task for posting videos to TikTok. Runs every minute and processes all campaigns that are due for posting.'
            }
        )
        
        self.stdout.write(self.style.SUCCESS("   ✅ TikTok posting task created (tiktok_posting queue)"))

    def create_health_check_task(self):
        """Create system health check task that runs every 5 minutes"""
        schedule, _ = IntervalSchedule.objects.get_or_create(
            every=5,
            period=IntervalSchedule.MINUTES
        )

        PeriodicTask.objects.update_or_create(
            name='Run system health check every 5 minutes',
            defaults={
                'interval': schedule,
                'task': 'scrolling_ai_app.distributed_tasks.check_system_resources_task',
                'args': json.dumps([]),
                'kwargs': json.dumps({}),
                'enabled': True,
                'description': 'Monitors system resources (CPU, memory, disk) and worker health every 5 minutes.'
            }
        )
        
        self.stdout.write(self.style.SUCCESS("   ✅ Health check task created (default queue)"))

    def create_resource_monitoring_task(self):
        """Create resource monitoring task that runs every 10 minutes"""
        schedule, _ = IntervalSchedule.objects.get_or_create(
            every=10,
            period=IntervalSchedule.MINUTES
        )

        PeriodicTask.objects.update_or_create(
            name='Run resource monitoring every 10 minutes',
            defaults={
                'interval': schedule,
                'task': 'scrolling_ai_app.distributed_tasks.check_minio_connectivity_task',
                'args': json.dumps([]),
                'kwargs': json.dumps({}),
                'enabled': True,
                'description': 'Checks MinIO connectivity and other external service health every 10 minutes.'
            }
        )
        
        self.stdout.write(self.style.SUCCESS("   ✅ Resource monitoring task created (default queue)"))

    def create_queue_monitoring_task(self):
        """Create queue monitoring task that runs every 15 minutes"""
        schedule, _ = IntervalSchedule.objects.get_or_create(
            every=15,
            period=IntervalSchedule.MINUTES
        )

        PeriodicTask.objects.update_or_create(
            name='Run queue monitoring every 15 minutes',
            defaults={
                'interval': schedule,
                'task': 'scrolling_ai_app.distributed_tasks.monitor_queue_status_task',
                'args': json.dumps([]),
                'kwargs': json.dumps({}),
                'enabled': True,
                'description': 'Monitors queue lengths, task processing rates, and overall system performance every 15 minutes.'
            }
        )
        
        self.stdout.write(self.style.SUCCESS("   ✅ Queue monitoring task created (scheduler queue)"))

    def create_campaign_coordination_task(self):
        """Create campaign coordination task that runs every 30 minutes"""
        schedule, _ = IntervalSchedule.objects.get_or_create(
            every=30,
            period=IntervalSchedule.MINUTES
        )

        PeriodicTask.objects.update_or_create(
            name='Run campaign coordination every 30 minutes',
            defaults={
                'interval': schedule,
                'task': 'scrolling_ai_app.distributed_tasks.coordinate_campaign_task',
                'args': json.dumps([]),
                'kwargs': json.dumps({}),
                'enabled': True,
                'description': 'Coordinates campaign scheduling, resource allocation, and workflow orchestration every 30 minutes.'
            }
        )
        
        self.stdout.write(self.style.SUCCESS("   ✅ Campaign coordination task created (scheduler queue)"))

    def create_cleanup_task(self):
        """Create cleanup task that runs every hour"""
        schedule, _ = IntervalSchedule.objects.get_or_create(
            every=1,
            period=IntervalSchedule.HOURS
        )

        PeriodicTask.objects.update_or_create(
            name='Run cleanup task every hour',
            defaults={
                'interval': schedule,
                'task': 'scrolling_ai_app.distributed_tasks.cleanup_files_task',
                'args': json.dumps(['/tmp/celery_cleanup']),
                'kwargs': json.dumps({}),
                'enabled': True,
                'description': 'Cleans up temporary files, old logs, and expired task results every hour.'
            }
        )
        
        self.stdout.write(self.style.SUCCESS("   ✅ Cleanup task created (file_management queue)"))

    def create_high_priority_task(self):
        """Create high priority task for urgent operations (optional)"""
        schedule, _ = IntervalSchedule.objects.get_or_create(
            every=2,
            period=IntervalSchedule.MINUTES
        )

        PeriodicTask.objects.update_or_create(
            name='Run high priority operations every 2 minutes',
            defaults={
                'interval': schedule,
                'task': 'scrolling_ai_app.distributed_tasks.health_check',
                'args': json.dumps([]),
                'kwargs': json.dumps({'queue': 'high_priority'}),
                'enabled': False,  # Disabled by default, enable when needed
                'description': 'High priority operations for urgent tasks and system recovery. Disabled by default.'
            }
        )
        
        self.stdout.write(self.style.SUCCESS("   ⚠️  High priority task created (disabled by default)"))

    def create_video_processing_monitor(self):
        """Create video processing monitoring task (optional)"""
        schedule, _ = IntervalSchedule.objects.get_or_create(
            every=20,
            period=IntervalSchedule.MINUTES
        )

        PeriodicTask.objects.update_or_create(
            name='Monitor video processing every 20 minutes',
            defaults={
                'interval': schedule,
                'task': 'scrolling_ai_app.distributed_tasks.process_campaign_video_task',
                'args': json.dumps([]),
                'kwargs': json.dumps({'queue': 'video_processing'}),
                'enabled': False,  # Disabled by default, enable when needed
                'description': 'Monitors video processing queue and handles stuck video processing tasks. Disabled by default.'
            }
        )
        
        self.stdout.write(self.style.SUCCESS("   ⚠️  Video processing monitor created (disabled by default)"))
