module.exports = {
  apps: [
    // Celery Beat Scheduler
    {
      name: 'celery-beat',
      script: '/var/www/scrolling.ai-backend/scripts/celery_beat.sh',
      cwd: '/var/www/scrolling.ai-backend',
      instances: 1,
      autorestart: true,
      watch: false,
      max_memory_restart: '1G',
      log_file: './logs/celery_beat.log',
      out_file: './logs/celery_beat.log',
      error_file: './logs/celery_beat.log',
      log_date_format: 'YYYY-MM-DD HH:mm:ss Z'
    },

    // High Priority Worker (for urgent tasks)
    {
      name: 'celery-high-priority',
      script: '/var/www/scrolling.ai-backend/scripts/celery_high_priority.sh',
      cwd: '/var/www/scrolling.ai-backend',
      instances: 1,
      autorestart: true,
      watch: false,
      max_memory_restart: '2G',
      log_file: './logs/high_priority.log',
      out_file: './logs/high_priority.log',
      error_file: './logs/high_priority.log',
      log_date_format: 'YYYY-MM-DD HH:mm:ss Z'
    },

    // Default Worker (for general tasks)
    {
      name: 'celery-default',
      script: '/var/www/scrolling.ai-backend/scripts/celery_default.sh',
      cwd: '/var/www/scrolling.ai-backend',
      instances: 1,
      autorestart: true,
      watch: false,
      max_memory_restart: '2G',
      log_file: './logs/default_worker.log',
      out_file: './logs/default_worker.log',
      error_file: './logs/default_worker.log',
      log_date_format: 'YYYY-MM-DD HH:mm:ss Z'
    },

    // Video Processing Worker (CPU intensive)
    {
      name: 'celery-video-processing',
      script: '/var/www/scrolling.ai-backend/scripts/celery_video_processing.sh',
      cwd: '/var/www/scrolling.ai-backend',
      instances: 1,
      autorestart: true,
      watch: false,
      max_memory_restart: '4G',
      log_file: './logs/video_processor.log',
      out_file: './logs/video_processor.log',
      error_file: './logs/video_processor.log',
      log_date_format: 'YYYY-MM-DD HH:mm:ss Z'
    },

    // TikTok Posting Worker (API intensive)
    {
      name: 'celery-tiktok-posting',
      script: '/var/www/scrolling.ai-backend/scripts/celery_tiktok_posting.sh',
      cwd: '/var/www/scrolling.ai-backend',
      instances: 1,
      autorestart: true,
      watch: false,
      max_memory_restart: '1G',
      log_file: './logs/tiktok_poster.log',
      out_file: './logs/tiktok_poster.log',
      error_file: './logs/tiktok_poster.log',
      log_date_format: 'YYYY-MM-DD HH:mm:ss Z'
    },

    // File Management Worker (I/O intensive)
    {
      name: 'celery-file-management',
      script: '/var/www/scrolling.ai-backend/scripts/celery_file_management.sh',
      cwd: '/var/www/scrolling.ai-backend',
      instances: 1,
      autorestart: true,
      watch: false,
      max_memory_restart: '1G',
      log_file: './logs/file_manager.log',
      out_file: './logs/file_manager.log',
      error_file: './logs/file_manager.log',
      log_date_format: 'YYYY-MM-DD HH:mm:ss Z'
    },

    // Scheduler Worker (coordination tasks)
    {
      name: 'celery-scheduler',
      script: '/var/www/scrolling.ai-backend/scripts/celery_scheduler.sh',
      cwd: '/var/www/scrolling.ai-backend',
      instances: 1,
      autorestart: true,
      watch: false,
      max_memory_restart: '1G',
      log_file: './logs/scheduler.log',
      out_file: './logs/scheduler.log',
      error_file: './logs/scheduler.log',
      log_date_format: 'YYYY-MM-DD HH:mm:ss Z'
    }
  ]
}; 