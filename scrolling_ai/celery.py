# scrolling_ai/celery.py
import os
from celery import Celery
from kombu import Queue, Exchange

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'scrolling_ai.settings')

# Create Celery app
app = Celery('scrolling_ai')

# Configure Celery
app.config_from_object('django.conf:settings', namespace='CELERY')

# Define task routing
app.conf.task_routes = {
    # Video processing tasks - high CPU/memory intensive
    'scrolling_ai_app.tasks.process_campaign_video_task': {'queue': 'video_processing'},
    'scrolling_ai_app.tasks.encode_video_task': {'queue': 'video_processing'},
    'scrolling_ai_app.tasks.concatenate_videos_task': {'queue': 'video_processing'},
    'scrolling_ai_app.tasks.add_audio_to_video_task': {'queue': 'video_processing'},
    
    # TikTok posting tasks - API intensive
    'scrolling_ai_app.tasks.post_video': {'queue': 'tiktok_posting'},
    'scrolling_ai_app.tasks.post_video_task': {'queue': 'tiktok_posting'},
    'scrolling_ai_app.tasks.refresh_tiktok_token_task': {'queue': 'tiktok_posting'},
    
    # File management tasks - I/O intensive
    'scrolling_ai_app.tasks.upload_to_minio_task': {'queue': 'file_management'},
    'scrolling_ai_app.tasks.download_from_minio_task': {'queue': 'file_management'},
    'scrolling_ai_app.tasks.cleanup_files_task': {'queue': 'file_management'},
    
    # Scheduling and coordination tasks
    'scrolling_ai_app.tasks.schedule_campaign_task': {'queue': 'scheduler'},
    'scrolling_ai_app.tasks.coordinate_campaign_task': {'queue': 'scheduler'},
    'scrolling_ai_app.tasks.monitor_campaign_status_task': {'queue': 'scheduler'},
    
    # Distributed tasks
    'scrolling_ai_app.distributed_tasks.check_system_resources_task': {'queue': 'default'},
    'scrolling_ai_app.distributed_tasks.check_minio_connectivity_task': {'queue': 'default'},
    'scrolling_ai_app.distributed_tasks.cleanup_rate_limits_task': {'queue': 'default'},
    'scrolling_ai_app.distributed_tasks.schedule_campaign_task': {'queue': 'scheduler'},
    'scrolling_ai_app.distributed_tasks.coordinate_campaign_task': {'queue': 'scheduler'},
    'scrolling_ai_app.distributed_tasks.coordinate_all_campaigns_task': {'queue': 'scheduler'},
    'scrolling_ai_app.distributed_tasks.monitor_campaign_status_task': {'queue': 'scheduler'},
    'scrolling_ai_app.distributed_tasks.monitor_queue_status_task': {'queue': 'scheduler'},
    'scrolling_ai_app.distributed_tasks.cleanup_files_task': {'queue': 'file_management'},
    
    # Default queue for other tasks
    '*': {'queue': 'default'},
}

# Define queues with different priorities
app.conf.task_queues = (
    Queue('default', Exchange('default'), routing_key='default'),
    Queue('video_processing', Exchange('video_processing'), routing_key='video_processing'),
    Queue('tiktok_posting', Exchange('tiktok_posting'), routing_key='tiktok_posting'),
    Queue('file_management', Exchange('file_management'), routing_key='file_management'),
    Queue('scheduler', Exchange('scheduler'), routing_key='scheduler'),
    Queue('high_priority', Exchange('high_priority'), routing_key='high_priority'),
)

# Task serialization
app.conf.task_serializer = 'json'
app.conf.accept_content = ['json']
app.conf.result_serializer = 'json'
app.conf.timezone = 'Asia/Karachi'
app.conf.enable_utc = False

# Task execution settings
app.conf.task_always_eager = False
app.conf.task_eager_propagates = True

# Worker settings
app.conf.worker_prefetch_multiplier = 1  # Process one task at a time per worker
app.conf.worker_max_tasks_per_child = 1000  # Restart worker after 1000 tasks
app.conf.worker_disable_rate_limits = False

# Result backend settings
app.conf.result_backend = 'redis://localhost:6379/1'
app.conf.result_expires = 3600  # Results expire after 1 hour

# Task routing for chains and groups
app.conf.task_default_queue = 'default'
app.conf.task_default_exchange = 'default'
app.conf.task_default_routing_key = 'default'

# Beat scheduler settings
app.conf.beat_scheduler = 'django_celery_beat.schedulers:DatabaseScheduler'

# Task execution time limits
app.conf.task_soft_time_limit = 600  # 10 minutes soft limit
app.conf.task_time_limit = 900  # 15 minutes hard limit

# Task retry settings
app.conf.task_acks_late = True  # Acknowledge task after completion
app.conf.task_reject_on_worker_lost = True  # Reject task if worker dies

# Monitoring and health checks
app.conf.worker_send_task_events = True
app.conf.task_send_sent_event = True

# Auto-discover tasks
app.autodiscover_tasks()

# Health check task
@app.task(bind=True)
def health_check(self):
    """Health check task to monitor worker status"""
    return {
        'worker_id': self.request.id,
        'status': 'healthy',
        'timestamp': self.request.utcnow().isoformat()
    }

# Worker startup task
@app.task(bind=True)
def worker_startup(self):
    """Task executed when worker starts up"""
    print(f"🚀 Worker {self.request.hostname} started successfully")
    return {
        'worker_id': self.request.hostname,
        'status': 'started',
        'queues': list(self.app.conf.task_queues),
        'timestamp': self.request.utcnow().isoformat()
    }
