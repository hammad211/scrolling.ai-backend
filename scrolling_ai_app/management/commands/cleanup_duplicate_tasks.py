from django.core.management.base import BaseCommand
from django_celery_beat.models import PeriodicTask
from collections import defaultdict

class Command(BaseCommand):
    help = 'Clean up duplicate periodic tasks in the system'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Show what would be deleted without actually deleting',
        )

    def handle(self, *args, **options):
        dry_run = options.get('dry_run', False)
        
        # Group tasks by their base name (without timestamp)
        task_groups = defaultdict(list)
        
        # Find all campaign-related tasks
        campaign_tasks = PeriodicTask.objects.filter(
            name__startswith='Post video for campaign'
        ).order_by('date_changed')
        
        self.stdout.write(f"Found {campaign_tasks.count()} campaign-related tasks")
        
        # Group tasks by campaign and time
        for task in campaign_tasks:
            # Extract campaign ID and time from task name
            # Format: "Post video for campaign {id} at {HH:MM}"
            parts = task.name.split(' ')
            if len(parts) >= 7:  # Ensure proper format
                campaign_id = parts[4]
                time = parts[6]
                key = f"campaign_{campaign_id}_at_{time}"
                task_groups[key].append(task)
        
        # Count duplicates
        total_duplicates = 0
        tasks_to_delete = []
        
        for key, tasks in task_groups.items():
            if len(tasks) > 1:
                # Keep the most recent task, delete the rest
                tasks_to_keep = tasks[-1:]  # Keep the last (most recent)
                tasks_to_delete_group = tasks[:-1]  # Delete all but the last
                
                total_duplicates += len(tasks_to_delete_group)
                tasks_to_delete.extend(tasks_to_delete_group)
                
                self.stdout.write(
                    f"Found {len(tasks)} tasks for {key}, "
                    f"will delete {len(tasks_to_delete_group)} duplicates"
                )
        
        # Also check for global task duplicates
        global_tasks = PeriodicTask.objects.filter(
            name='Run post_video_task every minute'
        )
        
        if global_tasks.count() > 1:
            # Keep only one (preferably enabled one for TikTok posting)
            enabled_task = global_tasks.filter(enabled=True).first()
            if enabled_task:
                tasks_to_delete.extend(global_tasks.exclude(id=enabled_task.id))
            else:
                # If no enabled task, keep the first one and enable it
                first_task = global_tasks.first()
                first_task.enabled = True
                first_task.save()
                tasks_to_delete.extend(global_tasks.exclude(id=first_task.id))
            
            total_duplicates += global_tasks.count() - 1
            self.stdout.write(
                f"Found {global_tasks.count()} global tasks, "
                f"will delete {global_tasks.count() - 1} duplicates"
            )
        
        # Summary
        self.stdout.write(self.style.WARNING(
            f"\nTotal duplicate tasks to delete: {total_duplicates}"
        ))
        
        if dry_run:
            self.stdout.write(self.style.NOTICE(
                "DRY RUN - No tasks were deleted. Run without --dry-run to actually delete."
            ))
        else:
            # Delete duplicates
            for task in tasks_to_delete:
                task.delete()
            
            self.stdout.write(self.style.SUCCESS(
                f"Successfully deleted {total_duplicates} duplicate tasks!"
            )) 