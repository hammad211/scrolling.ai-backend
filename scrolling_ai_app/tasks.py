from celery import shared_task
import requests
from .models import Campaigns
from datetime import datetime

@shared_task
def post_video(campaign_id):
    print(f"📦 Posting video for campaign {campaign_id}")
    response = requests.post("http://127.0.0.1:8000/api/post-video/", json={"campaign_id": campaign_id})
    print(f"✅ Response: {response.status_code}, {response.text}")

@shared_task
def post_video_task():
    campaigns = Campaigns.objects.all()
    url = "http://127.0.0.1:8000/api/post-video/"

    # Get current time in HH:MM (24h format)
    current_time = datetime.now().strftime("%H:%M")
    print("Current time: ", current_time)
    for campaign in campaigns:
        # Skip if current time not in campaign.next_video_interval
        if current_time not in campaign.next_video_interval:
            continue
        if campaign.status == "PAUSED":
            continue

        payload = {
            "data": {
                'user_id': campaign.user_id,
                'video_id': campaign.video_id,
                'next_video_interval': campaign.next_video_interval,
            }
        }
        print("Payload")
        print(payload)
        try:
            print(f"📦 Sending POST for campaign {campaign.id} at {current_time}")
            response = requests.post(url, json=payload)
            print(f"✅ Response [{campaign.id}]: {response.status_code} - {response.text}")
        except requests.exceptions.RequestException as e:
            print(f"❌ Failed for campaign {campaign.id}: {str(e)}")