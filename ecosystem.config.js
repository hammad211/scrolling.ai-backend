module.exports = {
  apps: [
    // Celery Beat Scheduler
    {
      name: 'celery-beat',
      script: '/var/www/scrolling.ai-backend/venv/bin/celery',
      args: '-A scrolling_ai beat --loglevel=info --scheduler=django_celery_beat.schedulers:DatabaseScheduler',
      cwd: '/var/www/scrolling.ai-backend',
      instances: 1,
      autorestart: true,
      watch: false,
      max_memory_restart: '1G',
      env: {
        NODE_ENV: 'production',
        DJANGO_SETTINGS_MODULE: 'scrolling_ai.settings'
      },
      log_file: './logs/celery_beat.log',
      out_file: './logs/celery_beat.log',
      error_file: './logs/celery_beat.log',
      log_date_format: 'YYYY-MM-DD HH:mm:ss Z'
    },

    // High Priority Worker (for urgent tasks)
    {
      name: 'celery-high-priority',
      script: '/var/www/scrolling.ai-backend/venv/bin/celery',
      args: '-A scrolling_ai worker --loglevel=info --queues=high_priority --concurrency=2',
      cwd: '/var/www/scrolling.ai-backend',
      instances: 1,
      autorestart: true,
      watch: false,
      max_memory_restart: '2G',
      env: {
        NODE_ENV: 'production',
        DJANGO_SETTINGS_MODULE: 'scrolling_ai.settings'
      },
      log_file: './logs/high_priority.log',
      out_file: './logs/high_priority.log',
      error_file: './logs/high_priority.log',
      log_date_format: 'YYYY-MM-DD HH:mm:ss Z'
    },

    // Default Worker (for general tasks)
    {
      name: 'celery-default',
      script: '/var/www/scrolling.ai-backend/venv/bin/celery',
      args: '-A scrolling_ai worker --loglevel=info --queues=default --concurrency=4',
      cwd: '/var/www/scrolling.ai-backend',
      instances: 1,
      autorestart: true,
      watch: false,
      max_memory_restart: '2G',
      env: {
        NODE_ENV: 'production',
        DJANGO_SETTINGS_MODULE: 'scrolling_ai.settings'
      },
      log_file: './logs/default_worker.log',
      out_file: './logs/default_worker.log',
      error_file: './logs/default_worker.log',
      log_date_format: 'YYYY-MM-DD HH:mm:ss Z'
    },

    // Video Processing Worker (CPU intensive)
    {
      name: 'celery-video-processing',
      script: '/var/www/scrolling.ai-backend/venv/bin/celery',
      args: '-A scrolling_ai worker --loglevel=info --queues=video_processing --concurrency=2',
      cwd: '/var/www/scrolling.ai-backend',
      instances: 1,
      autorestart: true,
      watch: false,
      max_memory_restart: '4G',
      env: {
        NODE_ENV: 'production',
        DJANGO_SETTINGS_MODULE: 'scrolling_ai.settings'
      },
      log_file: './logs/video_processor.log',
      out_file: './logs/video_processor.log',
      error_file: './logs/video_processor.log',
      log_date_format: 'YYYY-MM-DD HH:mm:ss Z'
    },

    // TikTok Posting Worker (API intensive)
    {
      name: 'celery-tiktok-posting',
      script: '/var/www/scrolling.ai-backend/venv/bin/celery',
      args: '-A scrolling_ai worker --loglevel=info --queues=tiktok_posting --concurrency=3',
      cwd: '/var/www/scrolling.ai-backend',
      instances: 1,
      autorestart: true,
      watch: false,
      max_memory_restart: '1G',
      env: {
        NODE_ENV: 'production',
        DJANGO_SETTINGS_MODULE: 'scrolling_ai.settings'
      },
      log_file: './logs/tiktok_poster.log',
      out_file: './logs/tiktok_poster.log',
      error_file: './logs/tiktok_poster.log',
      log_date_format: 'YYYY-MM-DD HH:mm:ss Z'
    },

    // File Management Worker (I/O intensive)
    {
      name: 'celery-file-management',
      script: '/var/www/scrolling.ai-backend/venv/bin/celery',
      args: '-A scrolling_ai worker --loglevel=info --queues=file_management --concurrency=2',
      cwd: '/var/www/scrolling.ai-backend',
      instances: 1,
      autorestart: true,
      watch: false,
      max_memory_restart: '1G',
      env: {
        NODE_ENV: 'production',
        DJANGO_SETTINGS_MODULE: 'scrolling_ai.settings'
      },
      log_file: './logs/file_manager.log',
      out_file: './logs/file_manager.log',
      error_file: './logs/file_manager.log',
      log_date_format: 'YYYY-MM-DD HH:mm:ss Z'
    },

    // Scheduler Worker (coordination tasks)
    {
      name: 'celery-scheduler',
      script: '/var/www/scrolling.ai-backend/venv/bin/celery',
      args: '-A scrolling_ai worker --loglevel=info --queues=scheduler --concurrency=1',
      cwd: '/var/www/scrolling.ai-backend',
      instances: 1,
      autorestart: true,
      watch: false,
      max_memory_restart: '1G',
      env: {
        NODE_ENV: 'production',
        DJANGO_SETTINGS_MODULE: 'scrolling_ai.settings'
      },
      log_file: './logs/scheduler.log',
      out_file: './logs/scheduler.log',
      error_file: './logs/scheduler.log',
      log_date_format: 'YYYY-MM-DD HH:mm:ss Z'
    }
  ]
}; 