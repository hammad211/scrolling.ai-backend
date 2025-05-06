# app/consumers.py
import json
from channels.generic.websocket import AsyncWebsocketConsumer

class TaskStatusConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        self.email = self.scope["url_route"]["kwargs"]["email"]
        self.group_name = f"user_{self.email}"

        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await self.accept()

    async def disconnect(self, close_code):
        await self.channel_layer.group_discard(self.group_name, self.channel_name)

    async def task_status_update(self, event):
        await self.send(text_data=json.dumps(event["data"]))
