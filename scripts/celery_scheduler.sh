#!/bin/bash

# Scheduler Worker Wrapper
cd /var/www/scrolling.ai-backend
source venv/bin/activate
export DJANGO_SETTINGS_MODULE=scrolling_ai.settings

exec venv/bin/celery -A scrolling_ai worker --loglevel=info --queues=scheduler --concurrency=1 -n celery-scheduler@scrolling-ai 