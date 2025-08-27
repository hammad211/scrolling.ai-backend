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

def comprehensive_campaign_cleanup(campaign_id, user_id=None):
    """
    Comprehensive cleanup function for campaign deletion.
    This function handles all cleanup tasks in a centralized way.
    
    Args:
        campaign_id (int): The ID of the campaign to clean up
        user_id (int, optional): The user ID for additional cleanup tasks
    
    Returns:
        dict: Cleanup results with status and details
    """
    cleanup_results = {
        'campaign_id': campaign_id,
        'periodic_tasks_cleaned': False,
        'orphaned_tasks_cleaned': False,
        'celery_tasks_revoked': False,
        'temporary_files_cleaned': False,
        'minio_objects_cleaned': False,
        'errors': []
    }
    
    try:
        # 1. Clean up periodic tasks
        try:
            cleanup_campaign_tasks(campaign_id)
            cleanup_results['periodic_tasks_cleaned'] = True
            print(f"✅ Cleaned up periodic tasks for campaign {campaign_id}")
        except Exception as e:
            error_msg = f"Failed to clean up periodic tasks: {str(e)}"
            cleanup_results['errors'].append(error_msg)
            print(f"❌ {error_msg}")
        
        # 2. Clean up orphaned periodic tasks
        try:
            orphaned_tasks = PeriodicTask.objects.filter(
                name__contains=f"campaign {campaign_id}"
            )
            
            if orphaned_tasks.exists():
                orphaned_count = orphaned_tasks.count()
                orphaned_tasks.delete()
                cleanup_results['orphaned_tasks_cleaned'] = True
                print(f"✅ Cleaned up {orphaned_count} orphaned periodic tasks for campaign {campaign_id}")
            else:
                cleanup_results['orphaned_tasks_cleaned'] = True
                print(f"ℹ️ No orphaned periodic tasks found for campaign {campaign_id}")
        except Exception as e:
            error_msg = f"Failed to clean up orphaned tasks: {str(e)}"
            cleanup_results['errors'].append(error_msg)
            print(f"❌ {error_msg}")
        
        # 3. Clean up temporary files (if user_id provided)
        if user_id:
            try:
                import os
                from .helpers.create_video import remove_folders_and_files
                
                BASE_DIR = os.path.dirname(os.path.abspath(__file__))
                campaign_dir = os.path.join(BASE_DIR, "tmp_videos", "campaigns", f"{user_id}_{campaign_id}")
                
                if os.path.exists(campaign_dir):
                    remove_folders_and_files(campaign_dir)
                    cleanup_results['temporary_files_cleaned'] = True
                    print(f"✅ Cleaned up temporary files for campaign {campaign_id}")
                else:
                    cleanup_results['temporary_files_cleaned'] = True
                    print(f"ℹ️ No temporary files found for campaign {campaign_id}")
            except Exception as e:
                error_msg = f"Failed to clean up temporary files: {str(e)}"
                cleanup_results['errors'].append(error_msg)
                print(f"❌ {error_msg}")
        
        # 4. Clean up MinIO objects (optional - requires campaign data)
        try:
            from .models import Campaigns
            campaign = Campaigns.objects.filter(id=campaign_id).first()
            
            if campaign and campaign.file:
                import os
                from minio import Minio
                
                ENDPOINT_HETZNER = os.getenv('ENDPOINT_HETZNER')
                ACCESS_KEY_HETZNER = os.getenv('ACCESS_KEY_HETZNER')
                SECRET_KEY_HETZNER = os.getenv('SECRET_KEY_HETZNER')
                BUCKET_HETZNER = os.getenv('BUCKET_HETZNER')
                
                if all([ENDPOINT_HETZNER, ACCESS_KEY_HETZNER, SECRET_KEY_HETZNER, BUCKET_HETZNER]):
                    from .tasks import create_robust_minio_client
                    client = create_robust_minio_client()
                    
                    # Remove main video file
                    if campaign.file and not campaign.file.startswith('http'):
                        try:
                            client.remove_object(BUCKET_HETZNER, campaign.file)
                            cleanup_results['minio_objects_cleaned'] = True
                            print(f"✅ Removed MinIO object: {campaign.file}")
                        except Exception as e:
                            print(f"⚠️ Warning: Could not remove MinIO object {campaign.file}: {str(e)}")
                    
                    # Remove generated video files
                    if campaign.generated_video_ids:
                        from .models import GeneratedMedia
                        for video_id in campaign.generated_video_ids:
                            try:
                                generated_media = GeneratedMedia.objects.filter(id=video_id).first()
                                if generated_media and generated_media.file:
                                    client.remove_object(BUCKET_HETZNER, generated_media.file)
                                    print(f"✅ Removed generated video: {generated_media.file}")
                            except Exception as e:
                                print(f"⚠️ Warning: Could not remove generated video {video_id}: {str(e)}")
        except Exception as e:
            error_msg = f"Failed to clean up MinIO objects: {str(e)}"
            cleanup_results['errors'].append(error_msg)
            print(f"❌ {error_msg}")
        
        # 5. Revoke Celery tasks (if campaign has task_id)
        if campaign and campaign.task_id:
            try:
                from celery import current_app
                current_app.control.revoke(campaign.task_id, terminate=True)
                cleanup_results['celery_tasks_revoked'] = True
                print(f"✅ Revoked Celery task {campaign.task_id} for campaign {campaign_id}")
            except Exception as e:
                error_msg = f"Failed to revoke Celery task: {str(e)}"
                cleanup_results['errors'].append(error_msg)
                print(f"❌ {error_msg}")
        
        cleanup_results['success'] = len(cleanup_results['errors']) == 0
        return cleanup_results
        
    except Exception as e:
        error_msg = f"Critical error in comprehensive cleanup: {str(e)}"
        cleanup_results['errors'].append(error_msg)
        cleanup_results['success'] = False
        print(f"❌ {error_msg}")
        return cleanup_results
