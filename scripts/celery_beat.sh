#!/bin/bash

# Celery Beat Scheduler Wrapper
cd /var/www/scrolling.ai-backend
source venv/bin/activate
export DJANGO_SETTINGS_MODULE=scrolling_ai.settings

exec venv/bin/celery -A scrolling_ai beat --loglevel=info --scheduler=django_celery_beat.schedulers:DatabaseScheduler -n celery-beat@scrolling-ai 