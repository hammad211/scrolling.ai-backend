#!/bin/bash

# Distributed Celery Workers Startup Script
# This script starts multiple specialized Celery workers for different task types

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Configuration
PROJECT_DIR="/home/hp/OptimaGeeks/scrolling.ai-backend"
LOG_DIR="$PROJECT_DIR/logs"
PID_DIR="$PROJECT_DIR/pids"

# Create directories if they don't exist
mkdir -p "$LOG_DIR"
mkdir -p "$PID_DIR"

# Function to start a worker
start_worker() {
    local worker_name=$1
    local queue=$2
    local concurrency=$3
    local log_file="$LOG_DIR/${worker_name}.log"
    local pid_file="$PID_DIR/${worker_name}.pid"
    
    echo -e "${BLUE}🚀 Starting $worker_name worker...${NC}"
    
    # Check if worker is already running
    if [ -f "$pid_file" ] && kill -0 $(cat "$pid_file") 2>/dev/null; then
        echo -e "${YELLOW}⚠️  $worker_name worker is already running (PID: $(cat $pid_file))${NC}"
        return
    fi
    
    # Start the worker
    cd "$PROJECT_DIR"
    source venv/bin/activate
    
    celery -A scrolling_ai worker \
        --loglevel=INFO \
        --concurrency=$concurrency \
        --queues=$queue \
        --hostname=$worker_name@%h \
        --pidfile="$pid_file" \
        --logfile="$log_file" \
        --detach
    
    echo -e "${GREEN}✅ $worker_name worker started successfully${NC}"
    echo -e "   📁 Log file: $log_file"
    echo -e "   📄 PID file: $pid_file"
    echo ""
}

# Function to start beat scheduler
start_beat() {
    local log_file="$LOG_DIR/celery_beat.log"
    local pid_file="$PID_DIR/celery_beat.pid"
    
    echo -e "${BLUE}⏰ Starting Celery Beat scheduler...${NC}"
    
    # Check if beat is already running
    if [ -f "$pid_file" ] && kill -0 $(cat "$pid_file") 2>/dev/null; then
        echo -e "${YELLOW}⚠️  Celery Beat is already running (PID: $(cat $pid_file))${NC}"
        return
    fi
    
    # Start beat
    cd "$PROJECT_DIR"
    source venv/bin/activate
    
    celery -A scrolling_ai beat \
        --loglevel=INFO \
        --pidfile="$pid_file" \
        --logfile="$log_file" \
        --detach \
        --scheduler=django_celery_beat.schedulers:DatabaseScheduler
    
    echo -e "${GREEN}✅ Celery Beat started successfully${NC}"
    echo -e "   📁 Log file: $log_file"
    echo -e "   📄 PID file: $pid_file"
    echo ""
}

# Function to start monitor
start_monitor() {
    local log_file="$LOG_DIR/celery_monitor.log"
    local pid_file="$PID_DIR/celery_monitor.pid"
    
    echo -e "${BLUE}📊 Starting Celery Monitor...${NC}"
    
    # Check if monitor is already running
    if [ -f "$pid_file" ] && kill -0 $(cat "$pid_file") 2>/dev/null; then
        echo -e "${YELLOW}⚠️  Celery Monitor is already running (PID: $(cat $pid_file))${NC}"
        return
    fi
    
    # Start monitor
    cd "$PROJECT_DIR"
    source venv/bin/activate
    
    celery -A scrolling_ai flower \
        --port=5555 \
        --pidfile="$pid_file" \
        --logfile="$log_file" \
        --detach
    
    echo -e "${GREEN}✅ Celery Monitor (Flower) started successfully${NC}"
    echo -e "   🌐 Web interface: http://localhost:5555"
    echo -e "   📁 Log file: $log_file"
    echo -e "   📄 PID file: $pid_file"
    echo ""
}

# Main execution
echo -e "${GREEN}🎯 Starting Distributed Celery Workers${NC}"
echo "=========================================="
echo ""

# Start specialized workers
start_worker "video_processor" "video_processing" 2
start_worker "tiktok_poster" "tiktok_posting" 3
start_worker "file_manager" "file_management" 2
start_worker "scheduler" "scheduler" 1
start_worker "default_worker" "default" 2
start_worker "high_priority" "high_priority" 1

# Start beat scheduler
start_beat

# Start monitor (optional - uncomment if you want web monitoring)
# start_monitor

echo -e "${GREEN}🎉 All workers started successfully!${NC}"
echo ""
echo -e "${BLUE}📋 Worker Summary:${NC}"
echo "   🎬 Video Processor: 2 concurrent tasks"
echo "   📱 TikTok Poster: 3 concurrent tasks"
echo "   📁 File Manager: 2 concurrent tasks"
echo "   🎯 Scheduler: 1 concurrent task"
echo "   ⚡ Default Worker: 2 concurrent tasks"
echo "   🔥 High Priority: 1 concurrent task"
echo "   ⏰ Beat Scheduler: Running"
echo ""
echo -e "${YELLOW}📝 To stop all workers: ./scripts/stop_workers.sh${NC}"
echo -e "${YELLOW}📝 To check worker status: ./scripts/check_workers.sh${NC}"
echo "" 