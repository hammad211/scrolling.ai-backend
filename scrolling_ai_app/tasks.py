import time
import requests
from django.conf import settings
from .models import GeneratedMedia
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
import os
from dotenv import load_dotenv
load_dotenv()

def check_runway_tasks():
    media_entries = GeneratedMedia.objects.filter(status="PENDING")  # or whatever status you're tracking
    channel_layer = get_channel_layer()

    for media in media_entries:
        task_id = media.task_id
        url = f"https://api.dev.runwayml.com/v1/tasks/{task_id}"
        headers = {
            "Authorization": f"Bearer {os.getenv('RUNWAYML_API_KEY')}",
            "X-Runway-Version": "2024-11-06"
        }
        response = requests.get(url, headers=headers)
        if response.status_code == 200:
            data = response.json()
            if data.get("status") == "SUCCEEDED":
                output_url = data["output"][0]
                media.status = "SUCCEEDED"
                media.output_url = output_url
                media.save()

                # Send update via WebSocket
                async_to_sync(channel_layer.group_send)(
                    f"user_{media.user.id}",
                    {
                        "type": "task_update",
                        "message": {
                            "task_id": task_id,
                            "status": "SUCCEEDED",
                            "output_url": output_url
                        }
                    }
                )
