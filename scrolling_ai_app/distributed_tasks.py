"""
Distributed Celery Tasks for Scrolling AI Backend

This module contains specialized tasks that are distributed across different workers
to handle high load scenarios with 100+ users and different scheduled times.

Task Categories:
1. Video Processing Tasks (CPU/Memory intensive)
2. TikTok Posting Tasks (API intensive)
3. File Management Tasks (I/O intensive)
4. Scheduling Tasks (Coordination)
5. Monitoring Tasks (Health checks)
"""

from celery import shared_task, chain, group
from celery.utils.log import get_task_logger
import requests
import os
import time
import json
from datetime import datetime, timedelta
from django.utils import timezone
from django.db import transaction
from django.conf import settings
from .models import Campaigns, User, UserTikTokAccounts, GeneratedMedia
from .utils import get_valid_tiktok_access_token, refresh_tiktok_access_token

logger = get_task_logger(__name__)

# ============================================================================
# SCHEDULER TASKS (Coordination and Scheduling)
# ============================================================================

@shared_task(bind=True, queue='scheduler')
def schedule_campaign_task(self, campaign_id, queue=None):
    """
    Main scheduler task that coordinates the entire campaign workflow.
    This task orchestrates the sequence of operations for a campaign.
    """
    logger.info(f"🎯 Starting campaign scheduling for campaign {campaign_id}")
    
    try:
        campaign = Campaigns.objects.get(id=campaign_id)
        
        # Update campaign status
        campaign.status = "SCHEDULED"
        campaign.save()
        
        # Create the task chain for campaign processing
        workflow_chain = chain(
            validate_campaign_task.s(campaign_id),
            prepare_campaign_resources_task.s(campaign_id),
            process_campaign_video_task.s(campaign_id),
            upload_campaign_video_task.s(campaign_id),
            post_campaign_video_task.s(campaign_id),
            monitor_campaign_status_task.s(campaign_id)
        )
        
        # Execute the workflow
        result = workflow_chain.apply_async()
        
        logger.info(f"✅ Campaign {campaign_id} workflow scheduled successfully")
        return {
            'campaign_id': campaign_id,
            'status': 'scheduled',
            'workflow_id': result.id,
            'timestamp': timezone.now().isoformat()
        }
        
    except Campaigns.DoesNotExist:
        logger.error(f"❌ Campaign {campaign_id} not found")
        return {'error': 'Campaign not found', 'campaign_id': campaign_id}
    except Exception as e:
        logger.error(f"❌ Error scheduling campaign {campaign_id}: {str(e)}")
        return {'error': str(e), 'campaign_id': campaign_id}

@shared_task(bind=True, queue='scheduler')
def coordinate_campaign_task(self, campaign_id, queue=None):
    """
    Coordinates a specific campaign and manages resource allocation.
    """
    logger.info(f"🎯 Coordinating campaign {campaign_id}")
    
    try:
        # Check system resources
        resource_check = check_system_resources_task.delay()
        
        # Get campaign priority
        campaign = Campaigns.objects.get(id=campaign_id)
        priority = get_campaign_priority(campaign)
        
        # Schedule based on priority
        if priority == 'high':
            queue_name = 'high_priority'
        else:
            queue_name = 'default'
        
        # Schedule the campaign
        result = schedule_campaign_task.apply_async(
            args=[campaign_id],
            queue=queue_name,
            priority=priority
        )
        
        return {
            'campaign_id': campaign_id,
            'priority': priority,
            'queue': queue_name,
            'task_id': result.id
        }
        
    except Exception as e:
        logger.error(f"❌ Error coordinating campaign {campaign_id}: {str(e)}")
        return {'error': str(e), 'campaign_id': campaign_id}

@shared_task(bind=True, queue='scheduler')
def coordinate_all_campaigns_task(self, queue=None):
    """
    Coordinates all pending campaigns and manages resource allocation.
    This task is designed for periodic execution and doesn't require specific campaign IDs.
    """
    logger.info(f"🎯 Coordinating all pending campaigns")
    
    try:
        from django.utils import timezone
        from datetime import timedelta
        
        # Check system resources
        resource_check = check_system_resources_task.delay()
        
        # Get pending campaigns that need coordination
        pending_campaigns = Campaigns.objects.filter(
            status__in=['PENDING', 'SCHEDULING_DELAYED'],
            created_at__gte=timezone.now() - timedelta(hours=24)  # Only recent campaigns
        ).order_by('created_at')[:10]  # Limit to 10 campaigns per run
        
        coordinated_count = 0
        results = []
        
        for campaign in pending_campaigns:
            try:
                # Get campaign priority
                priority = get_campaign_priority(campaign)
                
                # Schedule based on priority
                if priority == 'high':
                    queue_name = 'high_priority'
                else:
                    queue_name = 'default'
                
                # Schedule the campaign
                result = schedule_campaign_task.apply_async(
                    args=[campaign.id],
                    queue=queue_name,
                    priority=priority
                )
                
                coordinated_count += 1
                results.append({
                    'campaign_id': campaign.id,
                    'priority': priority,
                    'queue': queue_name,
                    'task_id': result.id
                })
                
                logger.info(f"✅ Coordinated campaign {campaign.id} with priority {priority}")
                
            except Exception as e:
                logger.error(f"❌ Error coordinating campaign {campaign.id}: {str(e)}")
                results.append({
                    'campaign_id': campaign.id,
                    'error': str(e)
                })
        
        logger.info(f"🎯 Coordination completed: {coordinated_count} campaigns processed")
        
        return {
            'coordinated_count': coordinated_count,
            'total_processed': len(pending_campaigns),
            'results': results,
            'timestamp': timezone.now().isoformat()
        }
        
    except Exception as e:
        logger.error(f"❌ Error in campaign coordination: {str(e)}")
        return {'error': str(e)}

@shared_task(bind=True, queue='scheduler')
def monitor_campaign_status_task(self, campaign_id, queue=None):
    """
    Monitors campaign status and handles failures/retries.
    """
    logger.info(f"📊 Monitoring campaign {campaign_id}")
    
    try:
        campaign = Campaigns.objects.get(id=campaign_id)
        
        # Check if campaign completed successfully
        if campaign.status == "SUCCEEDED":
            logger.info(f"✅ Campaign {campaign_id} completed successfully")
            return {'status': 'completed', 'campaign_id': campaign_id}
        
        # Check if campaign failed
        elif campaign.status == "FAILED":
            logger.warning(f"⚠️ Campaign {campaign_id} failed, attempting retry")
            
            # Retry logic
            retry_count = getattr(campaign, 'retry_count', 0)
            if retry_count < 3:
                campaign.retry_count = retry_count + 1
                campaign.status = "RETRYING"
                campaign.save()
                
                # Retry the campaign
                return retry_campaign_task.delay(campaign_id)
            else:
                logger.error(f"❌ Campaign {campaign_id} failed after 3 retries")
                return {'status': 'failed', 'campaign_id': campaign_id, 'retries': retry_count}
        
        # Still processing
        else:
            logger.info(f"⏳ Campaign {campaign_id} still processing: {campaign.status}")
            return {'status': 'processing', 'campaign_id': campaign_id}
            
    except Exception as e:
        logger.error(f"❌ Error monitoring campaign {campaign_id}: {str(e)}")
        return {'error': str(e), 'campaign_id': campaign_id}

@shared_task(bind=True, queue='scheduler')
def monitor_queue_status_task(self, queue=None):
    """
    Monitors queue lengths, task processing rates, and overall system performance.
    This is a general monitoring task that doesn't require specific campaign IDs.
    """
    logger.info(f"📊 Monitoring queue status and system performance")
    
    try:
        from django_celery_beat.models import PeriodicTask
        from django.utils import timezone
        from datetime import timedelta
        
        # Get system statistics
        stats = {
            'timestamp': timezone.now().isoformat(),
            'active_periodic_tasks': PeriodicTask.objects.filter(enabled=True).count(),
            'total_campaigns': Campaigns.objects.count(),
            'pending_campaigns': Campaigns.objects.filter(status='PENDING').count(),
            'processing_campaigns': Campaigns.objects.filter(status__in=['PROCESSING', 'RUNNING']).count(),
            'succeeded_campaigns': Campaigns.objects.filter(status='SUCCEEDED').count(),
            'failed_campaigns': Campaigns.objects.filter(status='FAILED').count(),
        }
        
        # Check for stuck campaigns (PENDING for more than 30 minutes)
        timeout_threshold = timezone.now() - timedelta(minutes=30)
        stuck_campaigns = Campaigns.objects.filter(
            status="PENDING",
            created_at__lt=timeout_threshold
        )
        
        if stuck_campaigns.exists():
            logger.warning(f"⚠️ Found {stuck_campaigns.count()} stuck campaigns")
            for campaign in stuck_campaigns:
                campaign.status = "FAILED"
                campaign.save()
                logger.warning(f"   - Marked campaign {campaign.id} as FAILED (stuck)")
        
        # Log statistics
        logger.info(f"📈 System Statistics:")
        logger.info(f"   - Active Periodic Tasks: {stats['active_periodic_tasks']}")
        logger.info(f"   - Total Campaigns: {stats['total_campaigns']}")
        logger.info(f"   - Pending: {stats['pending_campaigns']}")
        logger.info(f"   - Processing: {stats['processing_campaigns']}")
        logger.info(f"   - Succeeded: {stats['succeeded_campaigns']}")
        logger.info(f"   - Failed: {stats['failed_campaigns']}")
        
        return {
            'status': 'monitoring_completed',
            'statistics': stats,
            'stuck_campaigns_fixed': stuck_campaigns.count()
        }
        
    except Exception as e:
        logger.error(f"❌ Error monitoring queue status: {str(e)}")
        return {'error': str(e)}

# ============================================================================
# VALIDATION TASKS (Pre-processing)
# ============================================================================

@shared_task(bind=True, queue='default')
def validate_campaign_task(self, campaign_id, queue=None):
    """
    Validates campaign data and resources before processing.
    """
    logger.info(f"🔍 Validating campaign {campaign_id}")
    
    try:
        campaign = Campaigns.objects.get(id=campaign_id)
        
        # Validate campaign status
        if campaign.status == "PAUSED":
            return {'status': 'paused', 'campaign_id': campaign_id}
        
        # Validate TikTok account
        if not campaign.selected_tiktok_account and not campaign.user.selected_account:
            campaign.status = "FAILED"
            campaign.save()
            return {'error': 'No TikTok account found', 'campaign_id': campaign_id}
        
        # Validate video resources
        if not campaign.file and not (campaign.ugc_videos.exists() or campaign.demo_videos.exists()):
            campaign.status = "FAILED"
            campaign.save()
            return {'error': 'No video resources found', 'campaign_id': campaign_id}
        
        # Update status
        campaign.status = "VALIDATED"
        campaign.save()
        
        logger.info(f"✅ Campaign {campaign_id} validated successfully")
        return {'status': 'validated', 'campaign_id': campaign_id}
        
    except Exception as e:
        logger.error(f"❌ Error validating campaign {campaign_id}: {str(e)}")
        return {'error': str(e), 'campaign_id': campaign_id}

@shared_task(bind=True, queue='default')
def prepare_campaign_resources_task(self, campaign_id, queue=None):
    """
    Prepares and validates all resources needed for campaign processing.
    """
    logger.info(f"📦 Preparing resources for campaign {campaign_id}")
    
    try:
        campaign = Campaigns.objects.get(id=campaign_id)
        
        # Check TikTok token validity
        account = campaign.selected_tiktok_account or campaign.user.selected_account
        if account:
            success, access_token, error = get_valid_tiktok_access_token(account)
            if not success:
                logger.warning(f"⚠️ TikTok token refresh needed for campaign {campaign_id}")
                refresh_result = refresh_tiktok_token_task.delay(account.id)
        
        # Validate MinIO connectivity
        minio_check = check_minio_connectivity_task.delay()
        
        # Update status
        campaign.status = "RESOURCES_READY"
        campaign.save()
        
        logger.info(f"✅ Resources prepared for campaign {campaign_id}")
        return {'status': 'resources_ready', 'campaign_id': campaign_id}
        
    except Exception as e:
        logger.error(f"❌ Error preparing resources for campaign {campaign_id}: {str(e)}")
        return {'error': str(e), 'campaign_id': campaign_id}

# ============================================================================
# VIDEO PROCESSING TASKS (CPU/Memory Intensive)
# ============================================================================

@shared_task(bind=True, queue='video_processing')
def process_campaign_video_task(self, campaign_id):
    """
    Processes campaign video with selection logic and encoding.
    """
    logger.info(f"🎬 Processing video for campaign {campaign_id}")
    
    try:
        campaign = Campaigns.objects.get(id=campaign_id)
        
        # Update status
        campaign.status = "PROCESSING"
        campaign.save()
        
        # Check if we need to generate new video
        if campaign.ugc_videos.exists() or campaign.demo_videos.exists():
            # Generate new video from arrays
            result = generate_campaign_video_task.delay(campaign_id)
            return {'status': 'video_generation_started', 'campaign_id': campaign_id, 'task_id': result.id}
        else:
            # Use existing video
            logger.info(f"📹 Using existing video for campaign {campaign_id}")
            campaign.status = "VIDEO_READY"
            campaign.save()
            return {'status': 'video_ready', 'campaign_id': campaign_id}
            
    except Exception as e:
        logger.error(f"❌ Error processing video for campaign {campaign_id}: {str(e)}")
        campaign.status = "FAILED"
        campaign.save()
        return {'error': str(e), 'campaign_id': campaign_id}

@shared_task(bind=True, queue='video_processing')
def generate_campaign_video_task(self, campaign_id):
    """
    Generates new video from campaign arrays (UGC, demo, sounds).
    """
    logger.info(f"🎬 Generating new video for campaign {campaign_id}")
    
    try:
        # Import video processing functions
        from .helpers.create_video import encode_video, create_concat_file, concatenate_videos, remove_folders_and_files, add_multiline_text_to_video, compress_video_if_large
        
        campaign = Campaigns.objects.get(id=campaign_id)
        user = campaign.user
        
        # Create processing directory
        import os
        BASE_DIR = os.path.dirname(os.path.abspath(__file__))
        campaign_dir = os.path.join(BASE_DIR, "tmp_videos", "campaigns", f"{user.id}_{campaign_id}")
        os.makedirs(campaign_dir, exist_ok=True)
        
        # Download and process videos
        download_result = download_campaign_videos_task.delay(campaign_id, campaign_dir)
        
        # Wait for download completion
        download_status = download_result.get(timeout=300)
        
        if download_status.get('status') == 'success':
            # Process videos
            process_result = process_video_components_task.delay(campaign_id, campaign_dir)
            return process_result
        else:
            raise Exception(f"Failed to download videos: {download_status.get('error')}")
            
    except Exception as e:
        logger.error(f"❌ Error generating video for campaign {campaign_id}: {str(e)}")
        campaign.status = "FAILED"
        campaign.save()
        return {'error': str(e), 'campaign_id': campaign_id}

@shared_task(bind=True, queue='video_processing')
def encode_video_task(self, input_path, output_path, aspect_ratio="9:16"):
    """
    Encodes video to specified format and aspect ratio.
    """
    logger.info(f"🎬 Encoding video: {input_path} -> {output_path}")
    
    try:
        from .helpers.create_video import encode_video
        encode_video(input_path, output_path, aspect_ratio)
        
        logger.info(f"✅ Video encoded successfully: {output_path}")
        return {'status': 'encoded', 'output_path': output_path}
        
    except Exception as e:
        logger.error(f"❌ Error encoding video: {str(e)}")
        return {'error': str(e), 'input_path': input_path}

@shared_task(bind=True, queue='video_processing')
def concatenate_videos_task(self, concat_list_file, output_path, max_size_mb=50):
    """
    Concatenates multiple videos into a single video.
    """
    logger.info(f"🎬 Concatenating videos: {concat_list_file} -> {output_path}")
    
    try:
        from .helpers.create_video import concatenate_videos
        concatenate_videos(concat_list_file, output_path, max_size_mb)
        
        logger.info(f"✅ Videos concatenated successfully: {output_path}")
        return {'status': 'concatenated', 'output_path': output_path}
        
    except Exception as e:
        logger.error(f"❌ Error concatenating videos: {str(e)}")
        return {'error': str(e), 'concat_list_file': concat_list_file}

@shared_task(bind=True, queue='video_processing')
def add_audio_to_video_task(self, video_path, audio_path, output_path):
    """
    Adds audio to video file.
    """
    logger.info(f"🎵 Adding audio to video: {video_path} + {audio_path} -> {output_path}")
    
    try:
        from .helpers.create_video import add_audio_to_video
        success = add_audio_to_video(video_path, audio_path, output_path)
        
        if success:
            logger.info(f"✅ Audio added successfully: {output_path}")
            return {'status': 'audio_added', 'output_path': output_path}
        else:
            raise Exception("Failed to add audio to video")
            
    except Exception as e:
        logger.error(f"❌ Error adding audio to video: {str(e)}")
        return {'error': str(e), 'video_path': video_path}

# ============================================================================
# FILE MANAGEMENT TASKS (I/O Intensive)
# ============================================================================

@shared_task(bind=True, queue='file_management')
def upload_to_minio_task(self, bucket_name, object_name, file_path, content_type="video/mp4"):
    """
    Uploads file to MinIO storage with retry mechanism.
    """
    logger.info(f"📤 Uploading to MinIO: {file_path} -> {bucket_name}/{object_name}")
    
    try:
        from .tasks import create_robust_minio_client, upload_to_minio_with_retry
        
        client = create_robust_minio_client()
        success = upload_to_minio_with_retry(client, bucket_name, object_name, file_path, content_type)
        
        if success:
            logger.info(f"✅ File uploaded successfully: {object_name}")
            return {'status': 'uploaded', 'object_name': object_name}
        else:
            raise Exception("Upload failed after retries")
            
    except Exception as e:
        logger.error(f"❌ Error uploading to MinIO: {str(e)}")
        return {'error': str(e), 'file_path': file_path}

@shared_task(bind=True, queue='file_management')
def download_from_minio_task(self, bucket_name, object_name, local_path):
    """
    Downloads file from MinIO storage.
    """
    logger.info(f"📥 Downloading from MinIO: {bucket_name}/{object_name} -> {local_path}")
    
    try:
        from .tasks import create_robust_minio_client
        
        client = create_robust_minio_client()
        client.fget_object(bucket_name, object_name, local_path)
        
        logger.info(f"✅ File downloaded successfully: {local_path}")
        return {'status': 'downloaded', 'local_path': local_path}
        
    except Exception as e:
        logger.error(f"❌ Error downloading from MinIO: {str(e)}")
        return {'error': str(e), 'object_name': object_name}

@shared_task(bind=True, queue='file_management')
def cleanup_files_task(self, directory_path, queue=None):
    """
    Cleans up temporary files and directories.
    """
    logger.info(f"🧹 Cleaning up directory: {directory_path}")
    
    try:
        import shutil
        import os
        
        if os.path.exists(directory_path):
            shutil.rmtree(directory_path)
            logger.info(f"✅ Directory cleaned up: {directory_path}")
            return {'status': 'cleaned', 'directory': directory_path}
        else:
            logger.info(f"ℹ️ Directory does not exist: {directory_path}")
            return {'status': 'not_found', 'directory': directory_path}
            
    except Exception as e:
        logger.error(f"❌ Error cleaning up directory: {str(e)}")
        return {'error': str(e), 'directory': directory_path}

# ============================================================================
# TIKTOK POSTING TASKS (API Intensive)
# ============================================================================

@shared_task(bind=True, queue='tiktok_posting')
def post_campaign_video_task(self, campaign_id, queue=None):
    """
    Posts campaign video to TikTok.
    """
    logger.info(f"📱 Posting video to TikTok for campaign {campaign_id}")
    
    try:
        campaign = Campaigns.objects.get(id=campaign_id)
        
        # Get TikTok account
        account = campaign.selected_tiktok_account or campaign.user.selected_account
        if not account:
            raise Exception("No TikTok account found")
        
        # Validate token
        success, access_token, error = get_valid_tiktok_access_token(account)
        if not success:
            raise Exception(f"TikTok token validation failed: {error}")
        
        # Prepare posting data
        payload = {
            'user_id': campaign.user_id,
            'video_url': campaign.file,
            'caption': campaign.description,
            'selected_account_id': account.id,
            'api_type': campaign.api_type
        }
        
        # Post to TikTok
        url = f"{settings.SERVER_URL}/api/post-video/"
        response = requests.post(url, json=payload, timeout=30)
        
        if response.status_code == 200:
            campaign.status = "POSTED"
            campaign.save()
            logger.info(f"✅ Video posted successfully for campaign {campaign_id}")
            return {'status': 'posted', 'campaign_id': campaign_id}
        else:
            raise Exception(f"TikTok API error: {response.status_code} - {response.text}")
            
    except Campaigns.DoesNotExist:
        logger.error(f"❌ Campaign {campaign_id} not found - skipping task (campaign may have been deleted)")
        return {'error': 'Campaign not found', 'campaign_id': campaign_id}
    except Exception as e:
        logger.error(f"❌ Error posting video for campaign {campaign_id}: {str(e)}")
        try:
            campaign = Campaigns.objects.get(id=campaign_id)
            campaign.status = "POST_FAILED"
            campaign.save()
        except Campaigns.DoesNotExist:
            logger.warning(f"⚠️ Campaign {campaign_id} not found when trying to update status")
        return {'error': str(e), 'campaign_id': campaign_id}

@shared_task(bind=True, queue='tiktok_posting')
def refresh_tiktok_token_task(self, account_id, queue=None):
    """
    Refreshes TikTok access token for a specific account.
    """
    logger.info(f"🔄 Refreshing TikTok token for account {account_id}")
    
    try:
        account = UserTikTokAccounts.objects.get(id=account_id)
        success, new_access_token, new_refresh_token, error = refresh_tiktok_access_token(account)
        
        if success:
            logger.info(f"✅ TikTok token refreshed successfully for account {account_id}")
            return {'status': 'refreshed', 'account_id': account_id}
        else:
            raise Exception(f"Token refresh failed: {error}")
            
    except Exception as e:
        logger.error(f"❌ Error refreshing TikTok token for account {account_id}: {str(e)}")
        return {'error': str(e), 'account_id': account_id}

# ============================================================================
# UTILITY TASKS
# ============================================================================

@shared_task(bind=True, queue='default')
def check_system_resources_task(self, queue=None):
    """
    Checks system resources (CPU, memory, disk space).
    """
    try:
        import psutil
        
        cpu_percent = psutil.cpu_percent(interval=1)
        memory = psutil.virtual_memory()
        disk = psutil.disk_usage('/')
        
        resources = {
            'cpu_percent': cpu_percent,
            'memory_percent': memory.percent,
            'disk_percent': disk.percent,
            'timestamp': timezone.now().isoformat()
        }
        
        logger.info(f"📊 System resources: CPU {cpu_percent}%, Memory {memory.percent}%, Disk {disk.percent}%")
        return resources
        
    except Exception as e:
        logger.error(f"❌ Error checking system resources: {str(e)}")
        return {'error': str(e)}

@shared_task(bind=True, queue='default')
def check_minio_connectivity_task(self, queue=None):
    """
    Checks MinIO connectivity and bucket access.
    """
    try:
        from .tasks import create_robust_minio_client
        
        client = create_robust_minio_client()
        bucket_name = os.getenv('BUCKET_HETZNER')
        
        if client.bucket_exists(bucket_name):
            logger.info(f"✅ MinIO connectivity check passed")
            return {'status': 'connected', 'bucket': bucket_name}
        else:
            raise Exception(f"Bucket {bucket_name} does not exist")
            
    except Exception as e:
        logger.error(f"❌ MinIO connectivity check failed: {str(e)}")
        return {'error': str(e)}

@shared_task(bind=True, queue='default')
def retry_campaign_task(self, campaign_id, queue=None):
    """
    Retries a failed campaign.
    """
    logger.info(f"🔄 Retrying campaign {campaign_id}")
    
    try:
        campaign = Campaigns.objects.get(id=campaign_id)
        campaign.status = "RETRYING"
        campaign.save()
        
        # Schedule retry
        result = schedule_campaign_task.delay(campaign_id)
        
        return {'status': 'retry_scheduled', 'campaign_id': campaign_id, 'task_id': result.id}
        
    except Exception as e:
        logger.error(f"❌ Error retrying campaign {campaign_id}: {str(e)}")
        return {'error': str(e), 'campaign_id': campaign_id}

@shared_task(bind=True, queue='default')
def cleanup_rate_limits_task(self, queue=None):
    """
    Cleans up expired rate limits and resets daily counters.
    """
    logger.info("🧹 Cleaning up expired rate limits")
    
    try:
        from .rate_limit_utils import cleanup_expired_rate_limits
        
        expired_count, reset_count = cleanup_expired_rate_limits()
        
        logger.info(f"✅ Rate limit cleanup completed: {expired_count} expired limits reset, {reset_count} daily counters reset")
        return {
            'status': 'completed',
            'expired_limits_reset': expired_count,
            'daily_counters_reset': reset_count
        }
        
    except Exception as e:
        logger.error(f"❌ Rate limit cleanup failed: {str(e)}")
        return {'error': str(e)}

def get_campaign_priority(campaign):
    """
    Determines campaign priority based on various factors.
    """
    # High priority for campaigns with many followers or high engagement
    if hasattr(campaign, 'priority') and campaign.priority == 'high':
        return 'high'
    
    # Default priority
    return 'normal' 