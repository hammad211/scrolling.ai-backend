module.exports = {
  apps: [
    // Celery Video Processing Worker
    {
      name: 'celery-video-processing',
      script: 'celery',
      args: [
        '-A', 'scrolling_ai',
        'worker',
        '--loglevel=info',
        '--queues=video_processing',
        '--concurrency=2',
        '--time-limit=300',
        '--soft-time-limit=240',
        '--max-tasks-per-child=100',
        '--pool=prefork',
        '--without-gossip',
        '--without-mingle',
        '--without-heartbeat'
      ],
      cwd: '/var/www/scrolling.ai-backend',
      interpreter: 'python',
      interpreter_args: ['-u'],
      instances: 1,
      exec_mode: 'fork',
      autorestart: true,
      watch: false,
      max_memory_restart: '2G',
      
      // Professional logging - single file per worker
      out_file: '/var/www/scrolling.ai-backend/logs/workers/celery-video-processing.log',
      error_file: '/var/www/scrolling.ai-backend/logs/workers/celery-video-processing.log',
      combine_logs: true,
      log_date_format: 'YYYY-MM-DD HH:mm:ss Z',
      
      // Environment
      env: {
        DJANGO_SETTINGS_MODULE: 'scrolling_ai.settings',
        PYTHONPATH: '/var/www/scrolling.ai-backend',
        C_FORCE_ROOT: '1'
      },
      
      // Restart policy
      min_uptime: '10s',
      max_restarts: 5,
      restart_delay: 4000
    },
    
    // Celery TikTok Posting Worker
    {
      name: 'celery-tiktok-posting',
      script: 'celery',
      args: [
        '-A', 'scrolling_ai',
        'worker',
        '--loglevel=info',
        '--queues=tiktok_posting',
        '--concurrency=1',
        '--time-limit=300',
        '--soft-time-limit=240',
        '--max-tasks-per-child=100',
        '--pool=prefork',
        '--without-gossip',
        '--without-mingle',
        '--without-heartbeat'
      ],
      cwd: '/var/www/scrolling.ai-backend',
      interpreter: 'python',
      interpreter_args: ['-u'],
      instances: 1,
      exec_mode: 'fork',
      autorestart: true,
      watch: false,
      max_memory_restart: '1G',
      
      // Professional logging
      out_file: '/var/www/scrolling.ai-backend/logs/workers/celery-tiktok-posting.log',
      error_file: '/var/www/scrolling.ai-backend/logs/workers/celery-tiktok-posting.log',
      combine_logs: true,
      log_date_format: 'YYYY-MM-DD HH:mm:ss Z',
      
      // Environment
      env: {
        DJANGO_SETTINGS_MODULE: 'scrolling_ai.settings',
        PYTHONPATH: '/var/www/scrolling.ai-backend',
        C_FORCE_ROOT: '1'
      },
      
      // Restart policy
      min_uptime: '10s',
      max_restarts: 5,
      restart_delay: 4000
    },
    
    // Celery File Management Worker
    {
      name: 'celery-file-management',
      script: 'celery',
      args: [
        '-A', 'scrolling_ai',
        'worker',
        '--loglevel=info',
        '--queues=file_management',
        '--concurrency=2',
        '--time-limit=300',
        '--soft-time-limit=240',
        '--max-tasks-per-child=100',
        '--pool=prefork',
        '--without-gossip',
        '--without-mingle',
        '--without-heartbeat'
      ],
      cwd: '/var/www/scrolling.ai-backend',
      interpreter: 'python',
      interpreter_args: ['-u'],
      instances: 1,
      exec_mode: 'fork',
      autorestart: true,
      watch: false,
      max_memory_restart: '1G',
      
      // Professional logging
      out_file: '/var/www/scrolling.ai-backend/logs/workers/celery-file-management.log',
      error_file: '/var/www/scrolling.ai-backend/logs/workers/celery-file-management.log',
      combine_logs: true,
      log_date_format: 'YYYY-MM-DD HH:mm:ss Z',
      
      // Environment
      env: {
        DJANGO_SETTINGS_MODULE: 'scrolling_ai.settings',
        PYTHONPATH: '/var/www/scrolling.ai-backend',
        C_FORCE_ROOT: '1'
      },
      
      // Restart policy
      min_uptime: '10s',
      max_restarts: 5,
      restart_delay: 4000
    },
    
    // Celery Default Worker
    {
      name: 'celery-default',
      script: 'celery',
      args: [
        '-A', 'scrolling_ai',
        'worker',
        '--loglevel=info',
        '--queues=default',
        '--concurrency=2',
        '--time-limit=300',
        '--soft-time-limit=240',
        '--max-tasks-per-child=100',
        '--pool=prefork',
        '--without-gossip',
        '--without-mingle',
        '--without-heartbeat'
      ],
      cwd: '/var/www/scrolling.ai-backend',
      interpreter: 'python',
      interpreter_args: ['-u'],
      instances: 1,
      exec_mode: 'fork',
      autorestart: true,
      watch: false,
      max_memory_restart: '1G',
      
      // Professional logging
      out_file: '/var/www/scrolling.ai-backend/logs/workers/celery-default.log',
      error_file: '/var/www/scrolling.ai-backend/logs/workers/celery-default.log',
      combine_logs: true,
      log_date_format: 'YYYY-MM-DD HH:mm:ss Z',
      
      // Environment
      env: {
        DJANGO_SETTINGS_MODULE: 'scrolling_ai.settings',
        PYTHONPATH: '/var/www/scrolling.ai-backend',
        C_FORCE_ROOT: '1'
      },
      
      // Restart policy
      min_uptime: '10s',
      max_restarts: 5,
      restart_delay: 4000
    },
    
    // Celery Scheduler Worker
    {
      name: 'celery-scheduler',
      script: 'celery',
      args: [
        '-A', 'scrolling_ai',
        'worker',
        '--loglevel=info',
        '--queues=scheduler',
        '--concurrency=1',
        '--time-limit=300',
        '--soft-time-limit=240',
        '--max-tasks-per-child=100',
        '--pool=prefork',
        '--without-gossip',
        '--without-mingle',
        '--without-heartbeat'
      ],
      cwd: '/var/www/scrolling.ai-backend',
      interpreter: 'python',
      interpreter_args: ['-u'],
      instances: 1,
      exec_mode: 'fork',
      autorestart: true,
      watch: false,
      max_memory_restart: '512M',
      
      // Professional logging
      out_file: '/var/www/scrolling.ai-backend/logs/workers/celery-scheduler.log',
      error_file: '/var/www/scrolling.ai-backend/logs/workers/celery-scheduler.log',
      combine_logs: true,
      log_date_format: 'YYYY-MM-DD HH:mm:ss Z',
      
      // Environment
      env: {
        DJANGO_SETTINGS_MODULE: 'scrolling_ai.settings',
        PYTHONPATH: '/var/www/scrolling.ai-backend',
        C_FORCE_ROOT: '1'
      },
      
      // Restart policy
      min_uptime: '10s',
      max_restarts: 5,
      restart_delay: 4000
    },
    
    // Celery High Priority Worker
    {
      name: 'celery-high-priority',
      script: 'celery',
      args: [
        '-A', 'scrolling_ai',
        'worker',
        '--loglevel=info',
        '--queues=high_priority',
        '--concurrency=2',
        '--time-limit=300',
        '--soft-time-limit=240',
        '--max-tasks-per-child=100',
        '--pool=prefork',
        '--without-gossip',
        '--without-mingle',
        '--without-heartbeat'
      ],
      cwd: '/var/www/scrolling.ai-backend',
      interpreter: 'python',
      interpreter_args: ['-u'],
      instances: 1,
      exec_mode: 'fork',
      autorestart: true,
      watch: false,
      max_memory_restart: '1G',
      
      // Professional logging
      out_file: '/var/www/scrolling.ai-backend/logs/workers/celery-high-priority.log',
      error_file: '/var/www/scrolling.ai-backend/logs/workers/celery-high-priority.log',
      combine_logs: true,
      log_date_format: 'YYYY-MM-DD HH:mm:ss Z',
      
      // Environment
      env: {
        DJANGO_SETTINGS_MODULE: 'scrolling_ai.settings',
        PYTHONPATH: '/var/www/scrolling.ai-backend',
        C_FORCE_ROOT: '1'
      },
      
      // Restart policy
      min_uptime: '10s',
      max_restarts: 5,
      restart_delay: 4000
    },
    
    // Celery Beat Scheduler
    {
      name: 'celery-beat',
      script: 'celery',
      args: [
        '-A', 'scrolling_ai',
        'beat',
        '--loglevel=info',
        '--scheduler=django_celery_beat.schedulers:DatabaseScheduler'
      ],
      cwd: '/var/www/scrolling.ai-backend',
      interpreter: 'python',
      interpreter_args: ['-u'],
      instances: 1,
      exec_mode: 'fork',
      autorestart: true,
      watch: false,
      max_memory_restart: '512M',
      
      // Professional logging
      out_file: '/var/www/scrolling.ai-backend/logs/workers/celery-beat.log',
      error_file: '/var/www/scrolling.ai-backend/logs/workers/celery-beat.log',
      combine_logs: true,
      log_date_format: 'YYYY-MM-DD HH:mm:ss Z',
      
      // Environment
      env: {
        DJANGO_SETTINGS_MODULE: 'scrolling_ai.settings',
        PYTHONPATH: '/var/www/scrolling.ai-backend',
        C_FORCE_ROOT: '1'
      },
      
      // Restart policy
      min_uptime: '10s',
      max_restarts: 5,
      restart_delay: 4000
    }
  ]
} 