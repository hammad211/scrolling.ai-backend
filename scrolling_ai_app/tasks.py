from celery import shared_task
import requests

@shared_task
def post_video(campaign_id):
    print(f"📦 Posting video for campaign {campaign_id}")
    response = requests.post("http://127.0.0.1:8000/api/post-video/", json={"campaign_id": campaign_id})
    print(f"✅ Response: {response.status_code}, {response.text}")
