from celery import shared_task
import requests
import os
from .models import Campaigns
from datetime import datetime
from django.conf import settings
import time
from minio.error import S3Error
from urllib3.exceptions import SSLError, ProtocolError
from requests.exceptions import SSLError as RequestsSSLError
import urllib3

def create_robust_minio_client():
    """
    Create a MinIO client with robust SSL configuration to handle connection issues
    """
    from minio import Minio
    
    # Disable SSL warnings for better logging
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
    
    ENDPOINT_HETZNER = os.getenv('ENDPOINT_HETZNER')
    ACCESS_KEY_HETZNER = os.getenv('ACCESS_KEY_HETZNER')
    SECRET_KEY_HETZNER = os.getenv('SECRET_KEY_HETZNER')
    
    client = Minio(
        ENDPOINT_HETZNER,
        access_key=ACCESS_KEY_HETZNER,
        secret_key=SECRET_KEY_HETZNER,
        secure=True,
        http_client=urllib3.PoolManager(
            timeout=urllib3.Timeout.DEFAULT_TIMEOUT,
            retries=urllib3.Retry(
                total=3,
                backoff_factor=0.3,
                status_forcelist=[500, 502, 503, 504]
            )
        )
    )
    return client

def upload_to_minio_with_retry(client, bucket_name, object_name, file_path, content_type="video/mp4", max_retries=3, base_delay=2):
    """
    Upload file to MinIO with robust retry mechanism for SSL errors
    """
    for attempt in range(max_retries + 1):
        try:
            print(f"Uploading to MinIO (attempt {attempt + 1}/{max_retries + 1}): {object_name}")
            
            client.fput_object(
                bucket_name=bucket_name,
                object_name=object_name,
                file_path=file_path,
                content_type=content_type
            )
            
            # Validate upload by checking if file exists in MinIO
            try:
                client.stat_object(bucket_name, object_name)
                print(f"✅ Upload successful: {object_name}")
                return True
            except Exception as validation_error:
                print(f"❌ Upload validation failed: {str(validation_error)}")
                if attempt == max_retries:
                    raise validation_error
                continue
                
        except (S3Error, SSLError, ProtocolError, RequestsSSLError) as e:
            error_msg = f"SSL/Connection error during upload (attempt {attempt + 1}/{max_retries + 1}): {str(e)}"
            print(f"⚠️ {error_msg}")
            
            if attempt == max_retries:
                print(f"❌ Max retries reached. Upload failed permanently: {object_name}")
                raise Exception(f"Upload failed after {max_retries + 1} attempts: {str(e)}")
            
            # Exponential backoff with jitter
            delay = base_delay * (2 ** attempt) + (time.time() % 1)
            print(f"⏳ Retrying in {delay:.2f} seconds...")
            time.sleep(delay)
            
        except Exception as e:
            error_msg = f"Unexpected error during upload (attempt {attempt + 1}/{max_retries + 1}): {str(e)}"
            print(f"❌ {error_msg}")
            
            if attempt == max_retries:
                print(f"❌ Max retries reached. Upload failed permanently: {object_name}")
                raise Exception(f"Upload failed after {max_retries + 1} attempts: {str(e)}")
            
            # For non-SSL errors, use shorter delay
            delay = base_delay * (1.5 ** attempt)
            print(f"⏳ Retrying in {delay:.2f} seconds...")
            time.sleep(delay)
    
    return False

@shared_task(queue='tiktok_posting')
def post_video(campaign_id):
    """
    Individual campaign posting task - DEPRECATED
    This task is disabled to prevent double posting conflicts with the bulk posting system.
    The bulk posting system (post_video_task) handles all campaign posting with proper video generation.
    """
    print(f"⚠️ Individual post_video task called for campaign {campaign_id} - This is deprecated and will be skipped to prevent double posting")
    print(f"Campaign {campaign_id} posting is handled by the bulk posting system (post_video_task)")
    return  # Skip execution to prevent conflicts
    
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
        
        # Validate that the video file exists in MinIO before posting
        from minio import Minio
        import os
        
        ENDPOINT_HETZNER = os.getenv('ENDPOINT_HETZNER')
        ACCESS_KEY_HETZNER = os.getenv('ACCESS_KEY_HETZNER')
        SECRET_KEY_HETZNER = os.getenv('SECRET_KEY_HETZNER')
        BUCKET_HETZNER = os.getenv('BUCKET_HETZNER')
        
        client = create_robust_minio_client()
        
        # Handle corrupted filenames
        video_url = campaign.file
        if '.part.minio' in campaign.file:
            corrected_video_url = campaign.file.replace('.part.minio', '')
            try:
                client.stat_object(BUCKET_HETZNER, corrected_video_url)
                video_url = corrected_video_url
                print(f"✅ Using corrected video URL for campaign {campaign.id}: {corrected_video_url}")
            except Exception as e:
                print(f"❌ Could not find corrected video file for campaign {campaign.id}: {corrected_video_url}")
                return
        
        # Verify file exists in MinIO
        try:
            client.stat_object(BUCKET_HETZNER, video_url)
            print(f"✅ Video file exists in MinIO for campaign {campaign.id}: {video_url}")
        except Exception as e:
            print(f"❌ Video file not found in MinIO for campaign {campaign.id}: {video_url}")
            return
        
        payload = {
            'user_id': campaign.user_id,
            'video_url': video_url,
            'next_video_interval': campaign.next_video_interval,
            'caption': campaign.description,
            'selected_account_id': selected_account_id,
            'api_type': campaign.api_type
        }
        
        url = f"{settings.SERVER_URL}/api/post-video/"
        response = requests.post(url, json=payload)
        print(f"Post video response for campaign {campaign.id}: {response.status_code} - {response.text}")
        
        # Handle authentication errors in Celery tasks
        if response.status_code == 401:
            print(f"❌ TikTok authentication failed for campaign {campaign.id}")
            print(f"Authentication error response: {response.text}")
            
            # Try to parse the error response
            try:
                error_data = response.json()
                error_message = error_data.get('error', 'TikTok authentication failed')
                error_details = error_data.get('details', 'Access token is invalid')
            except (ValueError, KeyError):
                error_message = "TikTok authentication failed"
                error_details = "Access token is invalid"
            
            print(f"Authentication error for campaign {campaign.id}: {error_message}")
            print(f"Error details: {error_details}")
            
            # Update campaign status to indicate authentication error
            campaign.status = "AUTH_ERROR"
            campaign.save()
            
            # Don't retry - authentication errors need user intervention
            return
        
    except Campaigns.DoesNotExist:
        print(f"❌ Campaign {campaign_id} not found - skipping task (campaign may have been deleted)")
        # Don't retry - campaign doesn't exist
        return
    except Exception as e:
        print(f"Error posting video for campaign {campaign_id}: {str(e)}")

@shared_task(bind=True, queue='video_processing')
def process_campaign_video_task(self, campaign_id, media_id=None, demo_id=None, uploaded_video_id=None):
    """Process campaign video with new selection logic: one video from uploaded/UGC/default + demo + sound"""
    user_dir = None
    campaign = None
    
    try:
        import random
        from django.utils import timezone
        from minio import Minio
        from .models import GeneratedMedia, DemoVideos, UploadedVideos, DefaultAvatars
        from .helpers.create_video import encode_video, create_concat_file, concatenate_videos, remove_folders_and_files, add_multiline_text_to_video, compress_video_if_large
        
        # Get campaign and user
        campaign = Campaigns.objects.get(id=campaign_id)
        user = campaign.user
        
        # Set initial status to indicate processing
        campaign.status = "PROCESSING"
        campaign.save()
        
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
        # Create unique directory per campaign to avoid conflicts when multiple campaigns run simultaneously
        campaign_dir = os.path.join(base_dir, f"{user.id}_{campaign_id}")
        user_dir = campaign_dir
        os.makedirs(user_dir, exist_ok=True)
        
        # MinIO client setup - get from environment variables
        ENDPOINT_HETZNER = os.getenv('ENDPOINT_HETZNER')
        ACCESS_KEY_HETZNER = os.getenv('ACCESS_KEY_HETZNER')
        SECRET_KEY_HETZNER = os.getenv('SECRET_KEY_HETZNER')
        BUCKET_HETZNER = os.getenv('BUCKET_HETZNER')
        
        if not all([ENDPOINT_HETZNER, ACCESS_KEY_HETZNER, SECRET_KEY_HETZNER, BUCKET_HETZNER]):
            raise ValueError("Missing MinIO environment variables")
        
        client = create_robust_minio_client()
        
        # Validate MinIO connection
        if not client.bucket_exists(BUCKET_HETZNER):
            raise Exception(f"MinIO bucket {BUCKET_HETZNER} does not exist")
        
        encoded_files = []
        processing_errors = []
        
        # Get video arrays from campaign
        ugc_videos_list = list(campaign.ugc_videos.all())
        demo_videos_list = list(campaign.demo_videos.all())
        uploaded_videos_list = list(campaign.uploaded_videos.all())
        default_avatars_list = list(campaign.default_avatars.all())
        
        # Get sound arrays from campaign
        tiktok_sounds_list = list(campaign.tiktok_sounds.all())
        user_audios_list = list(campaign.user_audios.all())
        
        print(f"Processing campaign {campaign_id}: UGC videos: {len(ugc_videos_list)}, Demo videos: {len(demo_videos_list)}, Uploaded videos: {len(uploaded_videos_list)}, Default avatars: {len(default_avatars_list)}, TikTok sounds: {len(tiktok_sounds_list)}, User audios: {len(user_audios_list)}")
        
        # NEW LOGIC: Randomly select ONE video from uploaded, UGC, and default avatars combined
        main_video_candidates = []
        main_video_type = None
        selected_main_video = None
        
        # Add uploaded videos to candidates
        if uploaded_videos_list:
            main_video_candidates.extend([('uploaded', video) for video in uploaded_videos_list])
            print(f"Added {len(uploaded_videos_list)} uploaded videos to selection pool")
        
        # Add UGC videos to candidates
        if ugc_videos_list:
            main_video_candidates.extend([('ugc', video) for video in ugc_videos_list])
            print(f"Added {len(ugc_videos_list)} UGC videos to selection pool")
        
        # Add default avatars to candidates
        if default_avatars_list:
            main_video_candidates.extend([('default', video) for video in default_avatars_list])
            print(f"Added {len(default_avatars_list)} default avatars to selection pool")
        
        # Fallback to individual video parameters for backward compatibility
        if not main_video_candidates:
            if uploaded_video_id:
                try:
                    uploaded_video = UploadedVideos.objects.get(id=uploaded_video_id)
                    main_video_candidates.append(('uploaded', uploaded_video))
                    print("Added individual uploaded video to selection pool")
                except UploadedVideos.DoesNotExist:
                    print(f"Uploaded video with ID {uploaded_video_id} not found")
            
            if media_id:
                try:
                    media = GeneratedMedia.objects.get(id=media_id)
                    main_video_candidates.append(('ugc', media))
                    print("Added individual UGC video to selection pool")
                except GeneratedMedia.DoesNotExist:
                    print(f"Generated media with ID {media_id} not found")
        
        # Select one main video randomly
        if main_video_candidates:
            main_video_type, selected_main_video = random.choice(main_video_candidates)
            print(f"Selected {main_video_type} video: {selected_main_video.id}")
            
            try:
                main_video_path = os.path.join(user_dir, f"main_{main_video_type}.mp4")
                main_with_text_path = os.path.join(user_dir, f"main_{main_video_type}_with_text.mp4")
                encoded_main = os.path.join(user_dir, f"encoded_main_{main_video_type}.mp4")
                
                # Validate file exists in MinIO before downloading
                try:
                    client.stat_object(BUCKET_HETZNER, selected_main_video.file)
                except Exception as e:
                    raise Exception(f"{main_video_type.capitalize()} video file not found in MinIO: {selected_main_video.file}")
                
                client.fget_object(BUCKET_HETZNER, selected_main_video.file, main_video_path)
                
                # Validate downloaded file
                if not os.path.exists(main_video_path) or os.path.getsize(main_video_path) == 0:
                    raise Exception(f"Failed to download {main_video_type} video: {selected_main_video.file}")
                
                # Add hook text overlay to main video if hook is available
                if selected_hook and selected_alignment:
                    add_multiline_text_to_video(main_video_path, main_with_text_path, selected_hook, selected_alignment)
                    encode_video(main_with_text_path, encoded_main, "9:16")
                    print(f"Added hook text '{selected_hook}' to {main_video_type} video with {selected_alignment} alignment")
                else:
                    encode_video(main_video_path, encoded_main, "9:16")
                
                # Validate encoded file
                if not os.path.exists(encoded_main) or os.path.getsize(encoded_main) == 0:
                    raise Exception(f"{main_video_type.capitalize()} video encoding failed - output file is empty or missing")
                
                encoded_files.append(encoded_main)
                print(f"Processed selected {main_video_type} video: {selected_main_video.id}")
            except Exception as e:
                error_msg = f"Error processing {main_video_type} video: {str(e)}"
                print(error_msg)
                processing_errors.append(error_msg)
        else:
            print("No main video candidates available")
        
        # Process demo video - randomly select one demo video
        if demo_videos_list:
            try:
                selected_demo = random.choice(demo_videos_list)
                demo_video_path = os.path.join(user_dir, "demo.mp4")
                encoded_demo = os.path.join(user_dir, "encoded_demo.mp4")
                
                # Validate file exists in MinIO before downloading
                try:
                    client.stat_object(BUCKET_HETZNER, selected_demo.file)
                except Exception as e:
                    raise Exception(f"Demo video file not found in MinIO: {selected_demo.file}")
                
                client.fget_object(BUCKET_HETZNER, selected_demo.file, demo_video_path)
                
                # Validate downloaded file
                if not os.path.exists(demo_video_path) or os.path.getsize(demo_video_path) == 0:
                    raise Exception(f"Failed to download demo video: {selected_demo.file}")
                
                encode_video(demo_video_path, encoded_demo, "9:16")
                
                # Validate encoded file
                if not os.path.exists(encoded_demo) or os.path.getsize(encoded_demo) == 0:
                    raise Exception("Demo video encoding failed - output file is empty or missing")
                
                encoded_files.append(encoded_demo)
                print(f"Processed random demo video: {selected_demo.id}")
            except Exception as e:
                error_msg = f"Error processing demo video: {str(e)}"
                print(error_msg)
                processing_errors.append(error_msg)
        elif demo_id:
            # Backward compatibility for individual demo video
            try:
                demo = DemoVideos.objects.get(id=demo_id)
                demo_video_path = os.path.join(user_dir, "demo.mp4")
                encoded_demo = os.path.join(user_dir, "encoded_demo.mp4")
                
                # Validate file exists in MinIO before downloading
                try:
                    client.stat_object(BUCKET_HETZNER, demo.file)
                except Exception as e:
                    raise Exception(f"Demo video file not found in MinIO: {demo.file}")
                
                client.fget_object(BUCKET_HETZNER, demo.file, demo_video_path)
                
                # Validate downloaded file
                if not os.path.exists(demo_video_path) or os.path.getsize(demo_video_path) == 0:
                    raise Exception(f"Failed to download demo video: {demo.file}")
                
                encode_video(demo_video_path, encoded_demo, "9:16")
                
                # Validate encoded file
                if not os.path.exists(encoded_demo) or os.path.getsize(encoded_demo) == 0:
                    raise Exception("Demo video encoding failed - output file is empty or missing")
                
                encoded_files.append(encoded_demo)
            except Exception as e:
                error_msg = f"Error processing demo video: {str(e)}"
                print(error_msg)
                processing_errors.append(error_msg)
        
        # Check if any videos were processed successfully
        if not encoded_files:
            error_msg = f"No videos were processed successfully. Errors: {'; '.join(processing_errors)}"
            print(error_msg)
            campaign.status = "FAILED"
            campaign.save()
            if user_dir and os.path.exists(user_dir):
                remove_folders_and_files(user_dir)
            return
        
        # Process audio - select random sound if available
        selected_audio_path = None
        print(f"Processing campaign {campaign_id} sounds: TikTok sounds: {len(tiktok_sounds_list)}, User audios: {len(user_audios_list)}")
        
        if tiktok_sounds_list or user_audios_list:
            try:
                # Randomly select between TikTok sounds and user audios
                all_sounds = []
                if tiktok_sounds_list:
                    all_sounds.extend([('tiktok', sound) for sound in tiktok_sounds_list])
                    print(f"Added {len(tiktok_sounds_list)} TikTok sounds to selection pool")
                if user_audios_list:
                    all_sounds.extend([('user', audio) for audio in user_audios_list])
                    print(f"Added {len(user_audios_list)} user audios to selection pool")
                
                if all_sounds:
                    sound_type, selected_sound = random.choice(all_sounds)
                    audio_temp_path = os.path.join(user_dir, "temp_audio.mp3")
                    
                    print(f"Selected {sound_type} sound: {selected_sound.name if hasattr(selected_sound, 'name') else 'Unnamed'}")
                    print(f"Audio file path: {selected_sound.audio_file}")
                    
                    # Download audio file from MinIO
                    print(f"Downloading audio file from MinIO...")
                    client.fget_object(BUCKET_HETZNER, selected_sound.audio_file, audio_temp_path)
                    
                    # Validate downloaded audio file
                    if os.path.exists(audio_temp_path) and os.path.getsize(audio_temp_path) > 0:
                        selected_audio_path = audio_temp_path
                        sound_name = selected_sound.name if hasattr(selected_sound, 'name') else f"{sound_type} sound"
                        file_size = os.path.getsize(audio_temp_path)
                        print(f"✅ Successfully downloaded audio: {sound_name} ({sound_type}) - {file_size} bytes")
                    else:
                        print(f"❌ Failed to download audio file: {selected_sound.audio_file}")
                        if os.path.exists(audio_temp_path):
                            print(f"File exists but size is {os.path.getsize(audio_temp_path)} bytes")
                        else:
                            print("File does not exist after download")
                else:
                    print("No sounds available for selection")
            except Exception as e:
                print(f"❌ Error processing audio: {str(e)}")
                # Continue without audio if there's an error
        else:
            print(f"No sounds assigned to campaign {campaign_id}")
        
        # Create final video
        try:
            if len(encoded_files) == 1:
                final_video = encoded_files[0]
                # Apply compression to single video if it's too large
                if os.path.exists(final_video):
                    final_size_mb = os.path.getsize(final_video) / (1024 * 1024)
                    if final_size_mb > 50:  # If larger than 50MB
                        print(f"Single video is {final_size_mb:.2f} MB, applying compression...")
                        compressed_final = os.path.join(user_dir, "compressed_final.mp4")
                        from .helpers.create_video import compress_video_if_large
                        if compress_video_if_large(final_video, compressed_final, 50):
                            final_video = compressed_final
                        else:
                            print("Warning: Compression failed, using original video")
            else:
                concat_list_file = os.path.join(user_dir, "concat_list.txt")
                final_video = os.path.join(user_dir, "final_output.mp4")
                create_concat_file(encoded_files, concat_list_file)
                # Use compression with 50MB limit for concatenated videos
                concatenate_videos(concat_list_file, final_video, max_size_mb=50)
            
            # Validate final video
            if not os.path.exists(final_video) or os.path.getsize(final_video) == 0:
                raise Exception("Final video creation failed - output file is empty or missing")
            
            print(f"Final video created successfully: {final_video} ({os.path.getsize(final_video)} bytes)")
            
            # Add audio to the final video if audio was selected
            if selected_audio_path and os.path.exists(selected_audio_path):
                try:
                    print(f"🎵 Adding audio to final video...")
                    print(f"Audio file: {selected_audio_path}")
                    print(f"Video file: {final_video}")
                    
                    from .helpers.create_video import add_audio_to_video
                    video_with_audio = os.path.join(user_dir, "video_with_audio.mp4")
                    
                    print(f"Output file: {video_with_audio}")
                    if add_audio_to_video(final_video, selected_audio_path, video_with_audio):
                        final_video = video_with_audio
                        final_size = os.path.getsize(final_video)
                        print(f"✅ Successfully added audio to video - Final size: {final_size} bytes")
                    else:
                        print("❌ Failed to add audio to video, using original video")
                except Exception as e:
                    print(f"❌ Error adding audio to video: {str(e)}")
                    # Continue with original video if audio addition fails
            else:
                if selected_audio_path:
                    print(f"⚠️ Audio file not found at path: {selected_audio_path}")
                else:
                    print("ℹ️ No audio selected for this video")
        except Exception as e:
            error_msg = f"Error creating final video: {str(e)}"
            print(error_msg)
            campaign.status = "FAILED"
            campaign.save()
            if user_dir and os.path.exists(user_dir):
                remove_folders_and_files(user_dir)
            return
        
        # Upload to MinIO
        try:
            timestamped_name = f"{datetime.now().strftime('%Y-%m-%d_%H%M%S.%f')}_final.mp4"
            object_name = f"campaigns/{user.id}/{timestamped_name}"
            
            upload_to_minio_with_retry(client, BUCKET_HETZNER, object_name, final_video)
            
        except Exception as e:
            error_msg = f"Error uploading to MinIO: {str(e)}"
            print(error_msg)
            campaign.status = "FAILED"
            campaign.save()
            if user_dir and os.path.exists(user_dir):
                remove_folders_and_files(user_dir)
            return
        
        # Create GeneratedMedia record
        try:
            generated_media = GeneratedMedia.objects.create(
                user=user,
                file=object_name,
                status="SUCCEEDED",
                task_id=campaign.task_id,
                duration=0
            )
            print(f"GeneratedMedia record created: {generated_media.id}")
        except Exception as e:
            error_msg = f"Error creating GeneratedMedia record: {str(e)}"
            print(error_msg)
            campaign.status = "FAILED"
            campaign.save()
            if user_dir and os.path.exists(user_dir):
                remove_folders_and_files(user_dir)
            return
        
        # Update campaign
        try:
            if campaign.generated_video_ids is None:
                campaign.generated_video_ids = []
            
            campaign.generated_video_ids.append(str(generated_media.id))
            campaign.status = "SUCCEEDED"
            campaign.file = object_name
            campaign.needs_fresh_video = False  # Video generation completed successfully
            campaign.save()
            print(f"Campaign {campaign_id} updated successfully")
        except Exception as e:
            error_msg = f"Error updating campaign: {str(e)}"
            print(error_msg)
            campaign.status = "FAILED"
            campaign.save()
            if user_dir and os.path.exists(user_dir):
                remove_folders_and_files(user_dir)
            return
        
        # Cleanup
        if user_dir and os.path.exists(user_dir):
            remove_folders_and_files(user_dir)
        
        # Final summary
        final_video_size = os.path.getsize(final_video) if os.path.exists(final_video) else 0
        audio_status = "with audio" if selected_audio_path and os.path.exists(selected_audio_path) else "without audio"
        print(f"🎬 Campaign {campaign_id} processing completed successfully")
        print(f"📊 Final video: {final_video_size} bytes ({audio_status})")
        print(f"📁 Uploaded to: {object_name}")
        
    except Exception as e:
        error_msg = f"Campaign {campaign_id} processing failed: {str(e)}"
        print(error_msg)
        
        # Update campaign status to FAILED
        try:
            if campaign:
                campaign.status = "FAILED"
                campaign.save()
                print(f"Campaign {campaign_id} status updated to FAILED")
        except Exception as save_error:
            print(f"Error updating campaign status: {str(save_error)}")
        
        # Cleanup
        try:
            if user_dir and os.path.exists(user_dir):
                remove_folders_and_files(user_dir)
        except Exception as cleanup_error:
            print(f"Error during cleanup: {str(cleanup_error)}")
        
        # Don't retry - just log the error and finish
        # This prevents Celery from becoming overwhelmed with retries
        print(f"Campaign {campaign_id} processing failed permanently. No retry.")
        return

@shared_task(queue='tiktok_posting')
def post_video_task(queue=None):
    """Scheduled task to post videos at specified intervals with smart rate limit management"""
    from django.utils import timezone
    from django.db import transaction
    from datetime import timedelta
    from .rate_limit_utils import (
        smart_schedule_campaign, 
        record_api_call, 
        record_successful_post, 
        mark_account_rate_limited,
        check_account_availability
    )
    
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

        # Add deduplication logic to prevent duplicate posts
        # Check if this campaign was already posted recently (within last 5 minutes)
        cooldown_period = timedelta(minutes=5)
        current_time_aware = timezone.now()
        
        # Use select_for_update to prevent race conditions
        with transaction.atomic():
            campaign = Campaigns.objects.select_for_update().get(id=campaign.id)
            
            # Check if campaign was posted recently
            if hasattr(campaign, 'last_posted_at') and campaign.last_posted_at:
                time_since_last_post = current_time_aware - campaign.last_posted_at
                
                # Only apply cooldown if the campaign was posted very recently (within 2 minutes)
                # This prevents immediate duplicate posts while allowing schedule changes
                if time_since_last_post < timedelta(minutes=2):
                    print(f"Campaign {campaign.id} was posted very recently ({time_since_last_post.total_seconds():.0f}s ago). Skipping to prevent duplicates.")
                    continue
                
                # Check if this is a scheduled post at a new time (not a duplicate)
                # If the current time matches the scheduled time, allow posting even if posted recently
                if current_time in campaign.next_video_interval:
                    # This is a scheduled post - allow it even if posted recently (but not within 2 minutes)
                    print(f"Campaign {campaign.id} scheduled to post at {current_time} - allowing scheduled post")
                else:
                    # This is not a scheduled time - apply stricter cooldown
                    if time_since_last_post < cooldown_period:
                        print(f"Campaign {campaign.id} was posted recently ({time_since_last_post.total_seconds():.0f}s ago) and not at scheduled time. Skipping to prevent duplicates.")
                        continue
                
                # Additional check: prevent posting at the same time on the same day (but allow if it's a new scheduled time)
                last_posted_date = campaign.last_posted_at.date()
                current_date = current_time_aware.date()
                last_posted_time = campaign.last_posted_at.strftime("%H:%M")
                
                # Only block if it's the same time AND same day AND within 1 hour AND not a scheduled time
                if (last_posted_date == current_date and 
                    last_posted_time == current_time and 
                    time_since_last_post < timedelta(hours=1) and
                    current_time not in campaign.next_video_interval):  # Allow if it's a scheduled time
                    print(f"Campaign {campaign.id} was already posted today at {current_time} (not scheduled). Skipping to prevent duplicates.")
                    continue
            
            # Check if campaign is currently being processed (status indicates active processing)
            # Only skip if the campaign is actively being processed, not if it's just scheduled
            if campaign.status in ["PENDING", "PROCESSING"]:
                print(f"Campaign {campaign.id} is currently being processed (status: {campaign.status}). Skipping to prevent duplicates.")
                continue
            
            # For RUNNING status, we need to be more careful - only skip if it was posted very recently
            # This allows scheduled posts to proceed even if status is RUNNING
            if campaign.status == "RUNNING":
                # Check if the campaign was posted very recently (within last 1 minute)
                # This indicates it might be a duplicate post attempt
                if hasattr(campaign, 'last_posted_at') and campaign.last_posted_at:
                    time_since_last_post = current_time_aware - campaign.last_posted_at
                    if time_since_last_post < timedelta(minutes=1):
                        print(f"Campaign {campaign.id} was posted very recently ({time_since_last_post.total_seconds():.0f}s ago). Skipping to prevent duplicates.")
                        continue

        # Smart scheduling: Check if campaign can be posted based on rate limits
        can_schedule, reason, next_available, suggested_account_id = smart_schedule_campaign(campaign.id)
        
        if not can_schedule:
            print(f"⚠️ Campaign {campaign.id} cannot be scheduled: {reason}")
            if next_available:
                print(f"   Next available time: {next_available}")
            
            # Update campaign status to indicate scheduling delay
            with transaction.atomic():
                campaign = Campaigns.objects.select_for_update().get(id=campaign.id)
                campaign.status = "SCHEDULING_DELAYED"
                campaign.save()
            continue
        
        # Get the selected TikTok account ID for this campaign
        selected_account_id = suggested_account_id or None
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
        
        # Final availability check before proceeding
        can_post, reason, next_available = check_account_availability(selected_account_id)
        if not can_post:
            print(f"⚠️ Account {selected_account_id} not available for campaign {campaign.id}: {reason}")
            continue

        # Check if campaign has video arrays and needs new video generation
        ugc_videos_list = list(campaign.ugc_videos.all())
        demo_videos_list = list(campaign.demo_videos.all())
        
        video_url = campaign.file  # Default to existing file
        new_video_generated = False
        
        # PRIORITY: Check if we need to generate a new video FIRST before posting
        # This prevents posting the old video and then generating a new one
        if (ugc_videos_list or demo_videos_list) and campaign.needs_fresh_video:
            try:
                print(f"Generating new video for campaign {campaign.id} from arrays...")
                
                # Set campaign status to PROCESSING to indicate video generation is starting
                with transaction.atomic():
                    campaign = Campaigns.objects.select_for_update().get(id=campaign.id)
                    campaign.status = "PROCESSING"
                    campaign.save()
                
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
                        # Get the newly generated video URL
                        video_url = campaign.file
                        new_video_generated = True
                        print(f"New video generated successfully for campaign {campaign.id}")
                        print(f"New video URL: {video_url}")
                        print(f"Campaign {campaign.id} now has {len(campaign.generated_video_ids or [])} generated videos")
                        
                        # Mark that fresh video has been generated
                        with transaction.atomic():
                            campaign = Campaigns.objects.select_for_update().get(id=campaign.id)
                            campaign.needs_fresh_video = False
                            campaign.save()
                        break
                    elif campaign.status == "FAILED":
                        print(f"Video generation failed for campaign {campaign.id}")
                        # Don't continue with this campaign if generation failed
                        continue  # Skip this campaign
                    elif campaign.status == "PROCESSING":
                        # Still processing, wait a bit more
                        time.sleep(10)  # Check every 10 seconds
                        continue
                    else:
                        # Unknown status, wait a bit more
                        time.sleep(10)
                        continue
                
                if time.time() - start_time >= timeout:
                    print(f"Video generation timeout for campaign {campaign.id}")
                    # Mark campaign as failed due to timeout
                    campaign.status = "FAILED"
                    campaign.save()
                    continue  # Skip this campaign
                    
            except Exception as e:
                print(f"Error generating new video for campaign {campaign.id}: {e}")
                # Mark campaign as failed due to error
                campaign.status = "FAILED"
                campaign.save()
                # Fall back to existing video file if available
                if not campaign.file:
                    continue  # Skip if no video available
        elif campaign.needs_fresh_video and not (ugc_videos_list or demo_videos_list):
            # Campaign needs fresh video but has no video arrays - skip posting
            print(f"Campaign {campaign.id} needs fresh video but has no video arrays. Skipping posting.")
            continue
        elif ugc_videos_list or demo_videos_list:
            print(f"Campaign {campaign.id} has video arrays but doesn't need fresh video generation. Using existing video.")
        else:
            print(f"Campaign {campaign.id} has no video arrays. Using existing video.")

        # If we generated a new video, ensure we have a valid video URL before proceeding
        if new_video_generated and not video_url:
            print(f"❌ Error: New video was generated but no video URL found for campaign {campaign.id}")
            continue  # Skip this campaign
        
        # Log which video we're using for posting
        if new_video_generated:
            print(f"🎬 Using newly generated video for posting: {video_url}")
        else:
            print(f"🎬 Using existing video for posting: {video_url}")
        
        # Validate that the video file exists in MinIO before posting
        from minio import Minio
        import os
        
        ENDPOINT_HETZNER = os.getenv('ENDPOINT_HETZNER')
        ACCESS_KEY_HETZNER = os.getenv('ACCESS_KEY_HETZNER')
        SECRET_KEY_HETZNER = os.getenv('SECRET_KEY_HETZNER')
        BUCKET_HETZNER = os.getenv('BUCKET_HETZNER')
        
        client = create_robust_minio_client()
        
        # Handle corrupted filenames
        final_video_url = video_url
        if '.part.minio' in video_url:
            corrected_video_url = video_url.replace('.part.minio', '')
            try:
                client.stat_object(BUCKET_HETZNER, corrected_video_url)
                final_video_url = corrected_video_url
                print(f"✅ Using corrected video URL for campaign {campaign.id}: {corrected_video_url}")
            except Exception as e:
                print(f"❌ Could not find corrected video file for campaign {campaign.id}: {corrected_video_url}")
                continue  # Skip this campaign
        
        # Verify file exists in MinIO
        try:
            client.stat_object(BUCKET_HETZNER, final_video_url)
            print(f"✅ Video file exists in MinIO for campaign {campaign.id}: {final_video_url}")
        except Exception as e:
            print(f"❌ Video file not found in MinIO for campaign {campaign.id}: {final_video_url}")
            continue  # Skip this campaign
        
        payload = {
            'user_id': campaign.user_id,
            'video_url': final_video_url,
            'next_video_interval': campaign.next_video_interval,
            'caption': campaign.description,
            'selected_account_id': selected_account_id,
            'api_type': campaign.api_type

        }
        try:
            print(f"Sending POST for campaign {campaign.id} at {current_time}")
            print(f"Using TikTok account ID: {selected_account_id}")
            
            # Record API call for rate limit tracking
            record_api_call(selected_account_id)
            
            response = requests.post(url, json=payload)
            print(f"Response [{campaign.id}]: {response.status_code} - {response.text}")
            
            # Handle TikTok API rate limits (429 errors)
            if response.status_code == 429:
                print(f"⚠️ TikTok API rate limit exceeded for campaign {campaign.id}")
                print(f"Rate limit response: {response.text}")
                
                # Try to parse the error response for more details
                try:
                    error_data = response.json()
                    error_message = error_data.get('error', 'TikTok API rate limit exceeded')
                    error_details = error_data.get('details', 'Too many requests to TikTok API')
                except (ValueError, KeyError):
                    error_message = "TikTok API rate limit exceeded"
                    error_details = "Too many requests to TikTok API"
                
                # Log the rate limit error for monitoring
                print(f"Rate limit error for campaign {campaign.id}: {error_message}")
                print(f"Error details: {error_details}")
                
                # Mark account as rate limited in our tracking system
                mark_account_rate_limited(selected_account_id, reset_minutes=60)
                
                # Update campaign status to indicate rate limit
                with transaction.atomic():
                    campaign = Campaigns.objects.select_for_update().get(id=campaign.id)
                    campaign.status = "RATE_LIMITED"
                    campaign.save()
                
                # Continue to next campaign instead of retrying
                continue
                
            # Handle authentication errors
            elif response.status_code == 401:
                print(f"❌ TikTok authentication failed for campaign {campaign.id}")
                print(f"Authentication error response: {response.text}")
                
                # Try to parse the error response
                try:
                    error_data = response.json()
                    error_message = error_data.get('error', 'TikTok authentication failed')
                    error_details = error_data.get('details', 'Access token is invalid')
                except (ValueError, KeyError):
                    error_message = "TikTok authentication failed"
                    error_details = "Access token is invalid"
                
                print(f"Authentication error for campaign {campaign.id}: {error_message}")
                print(f"Error details: {error_details}")
                
                # Update campaign status to indicate authentication error
                with transaction.atomic():
                    campaign = Campaigns.objects.select_for_update().get(id=campaign.id)
                    campaign.status = "AUTH_ERROR"
                    campaign.save()
                
                # Don't retry - authentication errors need user intervention
                continue
                
            # Handle other API errors
            elif response.status_code >= 400 and response.status_code not in [401, 429]:
                print(f"❌ TikTok API error for campaign {campaign.id}: {response.status_code}")
                print(f"Error response: {response.text}")
                
                # Try to parse the error response
                try:
                    error_data = response.json()
                    error_message = error_data.get('error', f'TikTok API error: {response.status_code}')
                except (ValueError, KeyError):
                    error_message = f'TikTok API error: {response.status_code}'
                
                print(f"API error for campaign {campaign.id}: {error_message}")
                
                # Update campaign status to indicate API error
                with transaction.atomic():
                    campaign = Campaigns.objects.select_for_update().get(id=campaign.id)
                    campaign.status = "API_ERROR"
                    campaign.save()
                
                # Continue to next campaign instead of retrying
                continue
            
            # Success case - update last_posted_at only on successful posts
            elif response.status_code == 200:
                print(f"✅ Successfully posted campaign {campaign.id}")
                
                # Record successful post for rate limit tracking
                record_successful_post(selected_account_id)
                
                # Update last_posted_at timestamp to prevent duplicate posts
                with transaction.atomic():
                    campaign = Campaigns.objects.select_for_update().get(id=campaign.id)
                    campaign.last_posted_at = current_time_aware
                    campaign.status = "RUNNING"  # Reset status to RUNNING after successful post
                    campaign.needs_fresh_video = True  # Mark that next post should generate fresh video
                    campaign.save()
                    print(f"Updated last_posted_at for campaign {campaign.id}")
                    print(f"Marked campaign {campaign.id} for fresh video generation on next post")
                
        except requests.exceptions.RequestException as e:
            print(f"Failed for campaign {campaign.id}: {str(e)}")
            # Update campaign status to indicate network error
            with transaction.atomic():
                campaign = Campaigns.objects.select_for_update().get(id=campaign.id)
                campaign.status = "NETWORK_ERROR"
                campaign.save()
            continue