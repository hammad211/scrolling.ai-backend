# app/routing.py
from django.urls import re_path
from .consumers import TaskStatusConsumer

websocket_urlpatterns = [
    re_path(r"ws/task-status/(?P<email>[^/]+)/$", TaskStatusConsumer.as_asgi()),
]
