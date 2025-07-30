from celery import shared_task
import requests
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
            'caption': campaign.description,
            'selected_account_id': selected_account_id
        }
        
        print(f"Using TikTok account ID: {selected_account_id}")
        response = requests.post(f"{settings.SERVER_URL}/api/post-video/", json=payload)
        print(f"Response: {response.status_code}, {response.text}")
        
    except Campaigns.DoesNotExist:
        print(f"Campaign {campaign_id} not found")
    except Exception as e:
        print(f"Error posting video for campaign {campaign_id}: {str(e)}")

@shared_task
def post_video_task():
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

        payload = {
            'user_id': campaign.user_id,
            'video_url': campaign.file,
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