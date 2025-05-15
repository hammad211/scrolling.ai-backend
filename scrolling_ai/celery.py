# scrolling_ai/celery.py
import os
from celery import Celery

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'scrolling_ai.settings')

app = Celery('scrolling_ai')
app.config_from_object('django.conf:settings', namespace='CELERY')
app.autodiscover_tasks()
