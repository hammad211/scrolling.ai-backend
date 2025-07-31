from celery import shared_task
import requests
import os
from .models import Campaigns
from datetime import datetime
from django.conf import settings

@shared_task
def post_video(campaign_id):
    print(f"Posting video for campaign {campaign_id}")
    
    # Get the campaign to access its selected TikTok account
    try:
        campaign = Campaigns.objects.get(id=campaign_id)
        
        # Get the selected TikTok account ID for this campaign
        selected_account_id = None
        if campaign.selected_tiktok_account:
            selected_account_id = campaign.selected_tiktok_account.id
            print(f"Campaign {campaign.id} using campaign-specific TikTok account: {campaign.selected_tiktok_account.username}")
        elif campaign.user.selected_account:
            # Fallback to user's default selected account if campaign doesn't have one
            selected_account_id = campaign.user.selected_account.id
            print(f"Campaign {campaign.id} using user's default TikTok account: {campaign.user.selected_account.username}")
        else:
            print(f"Campaign {campaign.id} has no TikTok account selected - skipping")
            return
        
        payload = {
            'user_id': campaign.user_id,
            'video_url': campaign.file,
            'next_video_interval': campaign.next_video_interval,
            'caption': campaign.description,
            'selected_account_id': selected_account_id
        }
        
        url = f"{settings.SERVER_URL}/api/post-video/"
        response = requests.post(url, json=payload)
        print(f"Post video response for campaign {campaign.id}: {response.status_code} - {response.text}")
        
    except Exception as e:
        print(f"Error posting video for campaign {campaign_id}: {str(e)}")

@shared_task(bind=True)
def process_campaign_video_task(self, campaign_id, media_id=None, demo_id=None, uploaded_video_id=None):
    """Process campaign video with random selection from video arrays"""
    try:
        import random
        from django.utils import timezone
        from minio import Minio
        from .models import GeneratedMedia, DemoVideos, UploadedVideos
        from .helpers.create_video import encode_video, create_concat_file, concatenate_videos, remove_folders_and_files, add_multiline_text_to_video
        
        # Get campaign and user
        campaign = Campaigns.objects.get(id=campaign_id)
        user = campaign.user
        
        # Get hooks for this campaign (prioritize campaign-specific hooks, fallback to product hooks)
        available_hooks = []
        if campaign.hooks:
            available_hooks = campaign.hooks
            print(f"Using campaign-specific hooks: {len(available_hooks)} hooks available")
        elif campaign.product:
            from .models import ProductHooks
            product_hooks = ProductHooks.objects.filter(Products=campaign.product)
            available_hooks = [hook.text for hook in product_hooks]
            print(f"Using product hooks: {len(available_hooks)} hooks available")
        
        # Select random hook and alignment if hooks are available
        selected_hook = None
        selected_alignment = None
        if available_hooks:
            selected_hook = random.choice(available_hooks)
            selected_alignment = random.choice(['top', 'middle', 'bottom'])
            print(f"Selected hook: '{selected_hook}' with alignment: {selected_alignment}")
        
        # Setup directories
        BASE_DIR = os.path.dirname(os.path.abspath(__file__))
        base_dir = os.path.join(BASE_DIR, "tmp_videos", "campaigns")
        user_dir = os.path.join(base_dir, str(user.id))
        os.makedirs(user_dir, exist_ok=True)
        
        # MinIO client setup - get from environment variables
        ENDPOINT_HETZNER = os.getenv('ENDPOINT_HETZNER')
        ACCESS_KEY_HETZNER = os.getenv('ACCESS_KEY_HETZNER')
        SECRET_KEY_HETZNER = os.getenv('SECRET_KEY_HETZNER')
        BUCKET_HETZNER = os.getenv('BUCKET_HETZNER')
        
        client = Minio(
            ENDPOINT_HETZNER,
            access_key=ACCESS_KEY_HETZNER,
            secret_key=SECRET_KEY_HETZNER,
            secure=True
        )
        
        encoded_files = []
        
        # Get video arrays from campaign
        ugc_videos_list = list(campaign.ugc_videos.all())
        demo_videos_list = list(campaign.demo_videos.all())
        uploaded_videos_list = list(campaign.uploaded_videos.all())
        
        print(f"Processing campaign {campaign_id}: UGC videos: {len(ugc_videos_list)}, Demo videos: {len(demo_videos_list)}, Uploaded videos: {len(uploaded_videos_list)}")
        
        # Process UGC video - prioritize arrays over individual video
        if ugc_videos_list:
            try:
                selected_ugc = random.choice(ugc_videos_list)
                media_video_path = os.path.join(user_dir, "ugc_media.mp4")
                ugc_with_text_path = os.path.join(user_dir, "ugc_with_text.mp4")
                encoded_media = os.path.join(user_dir, "encoded_ugc_media.mp4")
                
                client.fget_object(BUCKET_HETZNER, selected_ugc.file, media_video_path)
                
                # Add hook text overlay to UGC video if hook is available
                if selected_hook and selected_alignment:
                    add_multiline_text_to_video(media_video_path, ugc_with_text_path, selected_hook, selected_alignment)
                    encode_video(ugc_with_text_path, encoded_media, "9:16")
                    print(f"Added hook text '{selected_hook}' to UGC video with {selected_alignment} alignment")
                else:
                    encode_video(media_video_path, encoded_media, "9:16")
                
                encoded_files.append(encoded_media)
                print(f"Processed random UGC video: {selected_ugc.id}")
            except Exception as e:
                print(f"Error processing random UGC video: {e}")
        elif media_id:
            try:
                media = GeneratedMedia.objects.get(id=media_id)
                media_video_path = os.path.join(user_dir, "media.mp4")
                ugc_with_text_path = os.path.join(user_dir, "ugc_with_text.mp4")
                encoded_media = os.path.join(user_dir, "encoded_media.mp4")
                
                client.fget_object(BUCKET_HETZNER, media.file, media_video_path)
                
                # Add hook text overlay to UGC video if hook is available
                if selected_hook and selected_alignment:
                    add_multiline_text_to_video(media_video_path, ugc_with_text_path, selected_hook, selected_alignment)
                    encode_video(ugc_with_text_path, encoded_media, "9:16")
                    print(f"Added hook text '{selected_hook}' to UGC video with {selected_alignment} alignment")
                else:
                    encode_video(media_video_path, encoded_media, "9:16")
                
                encoded_files.append(encoded_media)
            except Exception as e:
                print(f"Error processing generated media: {e}")
        
        # Process uploaded video - prioritize arrays over individual video
        if uploaded_videos_list:
            try:
                selected_uploaded = random.choice(uploaded_videos_list)
                uploaded_video_path = os.path.join(user_dir, "uploaded_video.mp4")
                encoded_uploaded = os.path.join(user_dir, "encoded_uploaded.mp4")
                
                client.fget_object(BUCKET_HETZNER, selected_uploaded.file, uploaded_video_path)
                encode_video(uploaded_video_path, encoded_uploaded, "9:16")
                encoded_files.append(encoded_uploaded)
                print(f"Processed random uploaded video: {selected_uploaded.id}")
            except Exception as e:
                print(f"Error processing random uploaded video: {e}")
        elif uploaded_video_id:
            # Backward compatibility for individual uploaded video
            try:
                uploaded_video = UploadedVideos.objects.get(id=uploaded_video_id)
                uploaded_video_path = os.path.join(user_dir, "uploaded_video.mp4")
                encoded_uploaded = os.path.join(user_dir, "encoded_uploaded.mp4")
                
                client.fget_object(BUCKET_HETZNER, uploaded_video.file, uploaded_video_path)
                encode_video(uploaded_video_path, encoded_uploaded, "9:16")
                encoded_files.append(encoded_uploaded)
            except Exception as e:
                print(f"Error processing uploaded video: {e}")
        
        # Process demo video - prioritize arrays over individual video
        if demo_videos_list:
            try:
                selected_demo = random.choice(demo_videos_list)
                demo_video_path = os.path.join(user_dir, "demo.mp4")
                encoded_demo = os.path.join(user_dir, "encoded_demo.mp4")
                
                client.fget_object(BUCKET_HETZNER, selected_demo.file, demo_video_path)
                encode_video(demo_video_path, encoded_demo, "9:16")
                encoded_files.append(encoded_demo)
                print(f"Processed random demo video: {selected_demo.id}")
            except Exception as e:
                print(f"Error processing random demo video: {e}")
        elif demo_id:
            try:
                demo = DemoVideos.objects.get(id=demo_id)
                demo_video_path = os.path.join(user_dir, "demo.mp4")
                encoded_demo = os.path.join(user_dir, "encoded_demo.mp4")
                
                client.fget_object(BUCKET_HETZNER, demo.file, demo_video_path)
                encode_video(demo_video_path, encoded_demo, "9:16")
                encoded_files.append(encoded_demo)
            except Exception as e:
                print(f"Error processing demo video: {e}")
        
        # Check if any videos were processed
        if not encoded_files:
            campaign.status = "FAILED"
            campaign.save()
            remove_folders_and_files(user_dir)
            return
        
        # Create final video
        if len(encoded_files) == 1:
            final_video = encoded_files[0]
        else:
            concat_list_file = os.path.join(user_dir, "concat_list.txt")
            final_video = os.path.join(user_dir, "final_output.mp4")
            create_concat_file(encoded_files, concat_list_file)
            concatenate_videos(concat_list_file, final_video)
        
        # Upload to MinIO
        timestamped_name = f"{datetime.now().strftime('%Y-%m-%d_%H%M%S.%f')}_final.mp4"
        object_name = f"campaigns/{user.id}/{timestamped_name}"
        
        if not client.bucket_exists(BUCKET_HETZNER):
            campaign.status = "FAILED"
            campaign.save()
            remove_folders_and_files(user_dir)
            return
        
        client.fput_object(
            bucket_name=BUCKET_HETZNER,
            object_name=object_name,
            file_path=final_video,
            content_type="video/mp4"
        )
        
        # Create GeneratedMedia record
        generated_media = GeneratedMedia.objects.create(
            user=user,
            file=object_name,
            status="SUCCEEDED",
            task_id=campaign.task_id,
            duration=0
        )
        
        # Update campaign
        if campaign.generated_video_ids is None:
            campaign.generated_video_ids = []
        
        campaign.generated_video_ids.append(str(generated_media.id))
        campaign.status = "SUCCEEDED"
        campaign.file = object_name
        campaign.save()
        
        remove_folders_and_files(user_dir)
        print(f"Campaign {campaign_id} processing completed successfully")
        
    except Exception as e:
        try:
            campaign = Campaigns.objects.get(id=campaign_id)
            campaign.status = "FAILED"
            campaign.save()
        except:
            pass
        print(f"Campaign {campaign_id} processing failed: {str(e)}")
        # Clean up
        try:
            remove_folders_and_files(user_dir)
        except:
            pass
        raise self.retry(exc=e, countdown=60, max_retries=3)

@shared_task
def post_video_task():
    """Scheduled task to post videos at specified intervals"""
    campaigns = Campaigns.objects.all()
    url = f"{settings.SERVER_URL}/api/post-video/"

    # Get current time in HH:MM (24h format)
    current_time = datetime.now().strftime("%H:%M")
    print("Current time: ", current_time)
    
    for campaign in campaigns:
        if current_time not in campaign.next_video_interval:
            continue
        if campaign.status == "PAUSED":
            continue

        # Get the selected TikTok account ID for this campaign
        selected_account_id = None
        if campaign.selected_tiktok_account:
            selected_account_id = campaign.selected_tiktok_account.id
            print(f"Campaign {campaign.id} using campaign-specific TikTok account: {campaign.selected_tiktok_account.username}")
        elif campaign.user.selected_account:
            # Fallback to user's default selected account if campaign doesn't have one
            selected_account_id = campaign.user.selected_account.id
            print(f"Campaign {campaign.id} using user's default TikTok account: {campaign.user.selected_account.username}")
        else:
            print(f"Campaign {campaign.id} has no TikTok account selected - skipping")
            continue

        # Check if campaign has video arrays and needs new video generation
        ugc_videos_list = list(campaign.ugc_videos.all())
        demo_videos_list = list(campaign.demo_videos.all())
        
        video_url = campaign.file  # Default to existing file
        
        # If campaign has video arrays, generate new video from random selection
        if ugc_videos_list or demo_videos_list:
            try:
                print(f"Generating new video for campaign {campaign.id} from arrays...")
                # Trigger new video generation with random selection
                task = process_campaign_video_task.delay(
                    campaign.id, None, None, None
                )
                
                # Wait for task completion (with timeout)
                import time
                timeout = 300  # 5 minutes timeout
                start_time = time.time()
                
                while time.time() - start_time < timeout:
                    # Refresh campaign from database
                    campaign.refresh_from_db()
                    if campaign.status == "SUCCEEDED":
                        video_url = campaign.file
                        print(f"New video generated successfully for campaign {campaign.id}")
                        print(f"Campaign {campaign.id} now has {len(campaign.generated_video_ids or [])} generated videos")
                        break
                    elif campaign.status == "FAILED":
                        print(f"Video generation failed for campaign {campaign.id}")
                        continue  # Skip this campaign
                    time.sleep(10)  # Check every 10 seconds
                
                if time.time() - start_time >= timeout:
                    print(f"Video generation timeout for campaign {campaign.id}")
                    continue  # Skip this campaign
                    
            except Exception as e:
                print(f"Error generating new video for campaign {campaign.id}: {e}")
                # Fall back to existing video file if available
                if not campaign.file:
                    continue  # Skip if no video available

        payload = {
            'user_id': campaign.user_id,
            'video_url': video_url,
            'next_video_interval': campaign.next_video_interval,
            'caption': campaign.description,
            'selected_account_id': selected_account_id
        }
        try:
            print(f"Sending POST for campaign {campaign.id} at {current_time}")
            print(f"Using TikTok account ID: {selected_account_id}")
            response = requests.post(url, json=payload)
            print(f"Response [{campaign.id}]: {response.status_code} - {response.text}")
        except requests.exceptions.RequestException as e:
            print(f"Failed for campaign {campaign.id}: {str(e)}")