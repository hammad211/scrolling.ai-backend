from django.core.management.base import BaseCommand
from django_celery_beat.models import PeriodicTask, IntervalSchedule
import json

class Command(BaseCommand):
    help = 'List and manage periodic tasks for the distributed Celery system'

    def add_arguments(self, parser):
        parser.add_argument(
            '--enable',
            type=str,
            help='Enable a specific task by name'
        )
        parser.add_argument(
            '--disable',
            type=str,
            help='Disable a specific task by name'
        )
        parser.add_argument(
            '--delete',
            type=str,
            help='Delete a specific task by name'
        )
        parser.add_argument(
            '--enable-all',
            action='store_true',
            help='Enable all tasks'
        )
        parser.add_argument(
            '--disable-all',
            action='store_true',
            help='Disable all tasks'
        )

    def handle(self, *args, **options):
        if options['enable']:
            self.enable_task(options['enable'])
        elif options['disable']:
            self.disable_task(options['disable'])
        elif options['delete']:
            self.delete_task(options['delete'])
        elif options['enable_all']:
            self.enable_all_tasks()
        elif options['disable_all']:
            self.disable_all_tasks()
        else:
            self.list_tasks()

    def list_tasks(self):
        """List all periodic tasks with their status"""
        self.stdout.write(self.style.SUCCESS("📋 Periodic Tasks for Distributed Celery System"))
        self.stdout.write("=" * 60)
        
        tasks = PeriodicTask.objects.all().order_by('name')
        
        if not tasks.exists():
            self.stdout.write(self.style.WARNING("No periodic tasks found. Run 'python manage.py create_periodic_tasks' to create them."))
            return
        
        for task in tasks:
            status = "🟢 ENABLED" if task.enabled else "🔴 DISABLED"
            queue = self.get_queue_from_task(task.task)
            
            self.stdout.write(f"\n📝 {task.name}")
            self.stdout.write(f"   Status: {status}")
            self.stdout.write(f"   Task: {task.task}")
            self.stdout.write(f"   Queue: {queue}")
            self.stdout.write(f"   Schedule: {task.interval}")
            
            if task.description:
                self.stdout.write(f"   Description: {task.description}")
            
            # Show task arguments if any
            if task.args and task.args != '[]':
                try:
                    args = json.loads(task.args)
                    if args:
                        self.stdout.write(f"   Args: {args}")
                except json.JSONDecodeError:
                    pass
            
            # Show task kwargs if any
            if task.kwargs and task.kwargs != '{}':
                try:
                    kwargs = json.loads(task.kwargs)
                    if kwargs:
                        self.stdout.write(f"   Kwargs: {kwargs}")
                except json.JSONDecodeError:
                    pass
        
        # Summary
        enabled_count = tasks.filter(enabled=True).count()
        total_count = tasks.count()
        
        self.stdout.write("\n" + "=" * 60)
        self.stdout.write(f"📊 Summary: {enabled_count}/{total_count} tasks enabled")
        
        if enabled_count == total_count:
            self.stdout.write(self.style.SUCCESS("✅ All tasks are enabled and ready!"))
        elif enabled_count == 0:
            self.stdout.write(self.style.WARNING("⚠️  All tasks are disabled!"))
        else:
            self.stdout.write(self.style.WARNING(f"⚠️  {total_count - enabled_count} tasks are disabled"))

    def enable_task(self, task_name):
        """Enable a specific task"""
        try:
            task = PeriodicTask.objects.get(name=task_name)
            task.enabled = True
            task.save()
            self.stdout.write(self.style.SUCCESS(f"✅ Enabled task: {task_name}"))
        except PeriodicTask.DoesNotExist:
            self.stdout.write(self.style.ERROR(f"❌ Task not found: {task_name}"))

    def disable_task(self, task_name):
        """Disable a specific task"""
        try:
            task = PeriodicTask.objects.get(name=task_name)
            task.enabled = False
            task.save()
            self.stdout.write(self.style.SUCCESS(f"✅ Disabled task: {task_name}"))
        except PeriodicTask.DoesNotExist:
            self.stdout.write(self.style.ERROR(f"❌ Task not found: {task_name}"))

    def delete_task(self, task_name):
        """Delete a specific task"""
        try:
            task = PeriodicTask.objects.get(name=task_name)
            task.delete()
            self.stdout.write(self.style.SUCCESS(f"✅ Deleted task: {task_name}"))
        except PeriodicTask.DoesNotExist:
            self.stdout.write(self.style.ERROR(f"❌ Task not found: {task_name}"))

    def enable_all_tasks(self):
        """Enable all tasks"""
        tasks = PeriodicTask.objects.all()
        enabled_count = 0
        
        for task in tasks:
            if not task.enabled:
                task.enabled = True
                task.save()
                enabled_count += 1
        
        self.stdout.write(self.style.SUCCESS(f"✅ Enabled {enabled_count} tasks"))

    def disable_all_tasks(self):
        """Disable all tasks"""
        tasks = PeriodicTask.objects.all()
        disabled_count = 0
        
        for task in tasks:
            if task.enabled:
                task.enabled = False
                task.save()
                disabled_count += 1
        
        self.stdout.write(self.style.SUCCESS(f"✅ Disabled {disabled_count} tasks"))

    def get_queue_from_task(self, task_name):
        """Get the queue name from task name"""
        queue_mapping = {
            'scrolling_ai_app.tasks.post_video_task': 'tiktok_posting',
            'scrolling_ai_app.distributed_tasks.check_system_resources_task': 'default',
            'scrolling_ai_app.distributed_tasks.check_minio_connectivity_task': 'default',
            'scrolling_ai_app.distributed_tasks.monitor_campaign_status_task': 'scheduler',
            'scrolling_ai_app.distributed_tasks.coordinate_campaign_task': 'scheduler',
            'scrolling_ai_app.distributed_tasks.cleanup_files_task': 'file_management',
            'scrolling_ai_app.distributed_tasks.health_check': 'high_priority',
            'scrolling_ai_app.distributed_tasks.process_campaign_video_task': 'video_processing',
        }
        
        return queue_mapping.get(task_name, 'default') 