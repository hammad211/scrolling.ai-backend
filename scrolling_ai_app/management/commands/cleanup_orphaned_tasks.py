#!/usr/bin/env python3
"""
Management command to clean up orphaned Celery tasks for non-existent campaigns.
This command helps resolve the issue where tasks are trying to process campaigns that no longer exist.
"""

from django.core.management.base import BaseCommand
from django_celery_beat.models import PeriodicTask
from scrolling_ai_app.models import Campaigns
from celery import current_app
import logging

logger = logging.getLogger(__name__)

class Command(BaseCommand):
    help = 'Clean up orphaned Celery tasks for non-existent campaigns'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Show what would be cleaned up without actually doing it',
        )
        parser.add_argument(
            '--campaign-ids',
            type=str,
            help='Comma-separated list of specific campaign IDs to clean up (e.g., "25,26")',
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        specific_campaign_ids = options.get('campaign_ids')
        
        self.stdout.write(
            self.style.SUCCESS('🧹 Starting orphaned task cleanup...')
        )
        
        if dry_run:
            self.stdout.write(
                self.style.WARNING('🔍 DRY RUN MODE - No changes will be made')
            )
        
        # Get all existing campaign IDs
        existing_campaign_ids = set(Campaigns.objects.values_list('id', flat=True))
        self.stdout.write(f"📊 Found {len(existing_campaign_ids)} existing campaigns")
        
        # Find orphaned periodic tasks
        orphaned_periodic_tasks = []
        
        if specific_campaign_ids:
            # Clean up specific campaign IDs
            campaign_ids_to_clean = [int(id.strip()) for id in specific_campaign_ids.split(',')]
            self.stdout.write(f"🎯 Targeting specific campaigns: {campaign_ids_to_clean}")
        else:
            # Find all periodic tasks that reference non-existent campaigns
            all_periodic_tasks = PeriodicTask.objects.filter(
                name__startswith="Post video for campaign"
            )
            
            for task in all_periodic_tasks:
                # Extract campaign ID from task name
                # Format: "Post video for campaign {id} at {time}"
                try:
                    parts = task.name.split()
                    if len(parts) >= 5 and parts[4].isdigit():
                        campaign_id = int(parts[4])
                        if campaign_id not in existing_campaign_ids:
                            orphaned_periodic_tasks.append((task, campaign_id))
                except (ValueError, IndexError):
                    # Skip tasks with malformed names
                    continue
        
        # Clean up periodic tasks
        if specific_campaign_ids:
            campaign_ids_to_clean = [int(id.strip()) for id in specific_campaign_ids.split(',')]
            for campaign_id in campaign_ids_to_clean:
                tasks = PeriodicTask.objects.filter(
                    name__startswith=f"Post video for campaign {campaign_id}"
                )
                for task in tasks:
                    orphaned_periodic_tasks.append((task, campaign_id))
        
        if orphaned_periodic_tasks:
            self.stdout.write(
                self.style.WARNING(f"🚨 Found {len(orphaned_periodic_tasks)} orphaned periodic tasks:")
            )
            
            for task, campaign_id in orphaned_periodic_tasks:
                self.stdout.write(f"   - {task.name} (Campaign {campaign_id} not found)")
            
            if not dry_run:
                # Delete orphaned periodic tasks
                task_ids = [task.id for task, _ in orphaned_periodic_tasks]
                deleted_count = PeriodicTask.objects.filter(id__in=task_ids).delete()[0]
                self.stdout.write(
                    self.style.SUCCESS(f"✅ Deleted {deleted_count} orphaned periodic tasks")
                )
            else:
                self.stdout.write(
                    self.style.WARNING(f"🔍 Would delete {len(orphaned_periodic_tasks)} orphaned periodic tasks")
                )
        else:
            self.stdout.write(
                self.style.SUCCESS("✅ No orphaned periodic tasks found")
            )
        
        # Clean up active Celery tasks (if possible)
        self.stdout.write("\n🔄 Checking for active Celery tasks...")
        
        try:
            # Get active tasks from Celery
            inspect = current_app.control.inspect()
            active_tasks = inspect.active()
            
            if active_tasks:
                orphaned_active_tasks = []
                
                for worker, tasks in active_tasks.items():
                    for task in tasks:
                        task_name = task.get('name', '')
                        task_args = task.get('args', [])
                        
                        # Check if it's a post_video task with a non-existent campaign ID
                        if 'post_video' in task_name and task_args:
                            try:
                                campaign_id = task_args[0] if isinstance(task_args, list) else task_args
                                if isinstance(campaign_id, (int, str)) and int(campaign_id) not in existing_campaign_ids:
                                    orphaned_active_tasks.append((task['id'], campaign_id, worker))
                            except (ValueError, TypeError):
                                continue
                
                if orphaned_active_tasks:
                    self.stdout.write(
                        self.style.WARNING(f"🚨 Found {len(orphaned_active_tasks)} orphaned active tasks:")
                    )
                    
                    for task_id, campaign_id, worker in orphaned_active_tasks:
                        self.stdout.write(f"   - Task {task_id} (Campaign {campaign_id}) on worker {worker}")
                    
                    if not dry_run:
                        # Revoke orphaned active tasks
                        task_ids_to_revoke = [task_id for task_id, _, _ in orphaned_active_tasks]
                        current_app.control.revoke(task_ids_to_revoke, terminate=True)
                        self.stdout.write(
                            self.style.SUCCESS(f"✅ Revoked {len(task_ids_to_revoke)} orphaned active tasks")
                        )
                    else:
                        self.stdout.write(
                            self.style.WARNING(f"🔍 Would revoke {len(orphaned_active_tasks)} orphaned active tasks")
                        )
                else:
                    self.stdout.write(
                        self.style.SUCCESS("✅ No orphaned active tasks found")
                    )
            else:
                self.stdout.write(
                    self.style.SUCCESS("✅ No active tasks found")
                )
                
        except Exception as e:
            self.stdout.write(
                self.style.ERROR(f"❌ Error checking active tasks: {str(e)}")
            )
        
        # Summary
        self.stdout.write("\n" + "="*50)
        if dry_run:
            self.stdout.write(
                self.style.WARNING("🔍 DRY RUN COMPLETED - No changes were made")
            )
            self.stdout.write("Run without --dry-run to actually clean up orphaned tasks")
        else:
            self.stdout.write(
                self.style.SUCCESS("✅ Cleanup completed successfully!")
            )
        
        self.stdout.write("\n💡 To prevent future orphaned tasks:")
        self.stdout.write("   1. Always use the delete_campaign API endpoint")
        self.stdout.write("   2. Ensure cleanup_campaign_tasks() is called when deleting campaigns")
        self.stdout.write("   3. Monitor logs for 'Campaigns matching query does not exist' errors")
