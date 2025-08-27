#!/bin/bash

# Distributed Celery Workers Stop Script
# This script stops all Celery workers gracefully

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Configuration
PROJECT_DIR="/home/hp/OptimaGeeks/scrolling.ai-backend"
PID_DIR="$PROJECT_DIR/pids"

# Function to stop a worker
stop_worker() {
    local worker_name=$1
    local pid_file="$PID_DIR/${worker_name}.pid"
    
    echo -e "${BLUE}🛑 Stopping $worker_name worker...${NC}"
    
    if [ -f "$pid_file" ]; then
        local pid=$(cat "$pid_file")
        if kill -0 "$pid" 2>/dev/null; then
            echo -e "   📄 Found PID: $pid"
            
            # Send SIGTERM first (graceful shutdown)
            kill -TERM "$pid"
            
            # Wait for graceful shutdown (up to 30 seconds)
            local count=0
            while kill -0 "$pid" 2>/dev/null && [ $count -lt 30 ]; do
                sleep 1
                count=$((count + 1))
                echo -e "   ⏳ Waiting for graceful shutdown... ($count/30)"
            done
            
            # Force kill if still running
            if kill -0 "$pid" 2>/dev/null; then
                echo -e "   ⚠️  Force killing worker..."
                kill -KILL "$pid"
                sleep 2
            fi
            
            # Remove PID file
            rm -f "$pid_file"
            echo -e "${GREEN}✅ $worker_name worker stopped successfully${NC}"
        else
            echo -e "${YELLOW}⚠️  $worker_name worker not running (PID file exists but process not found)${NC}"
            rm -f "$pid_file"
        fi
    else
        echo -e "${YELLOW}⚠️  $worker_name worker not running (no PID file)${NC}"
    fi
    echo ""
}

# Function to stop beat scheduler
stop_beat() {
    local pid_file="$PID_DIR/celery_beat.pid"
    
    echo -e "${BLUE}⏰ Stopping Celery Beat scheduler...${NC}"
    
    if [ -f "$pid_file" ]; then
        local pid=$(cat "$pid_file")
        if kill -0 "$pid" 2>/dev/null; then
            echo -e "   📄 Found PID: $pid"
            
            # Send SIGTERM first (graceful shutdown)
            kill -TERM "$pid"
            
            # Wait for graceful shutdown (up to 15 seconds)
            local count=0
            while kill -0 "$pid" 2>/dev/null && [ $count -lt 15 ]; do
                sleep 1
                count=$((count + 1))
                echo -e "   ⏳ Waiting for graceful shutdown... ($count/15)"
            done
            
            # Force kill if still running
            if kill -0 "$pid" 2>/dev/null; then
                echo -e "   ⚠️  Force killing beat scheduler..."
                kill -KILL "$pid"
                sleep 2
            fi
            
            # Remove PID file
            rm -f "$pid_file"
            echo -e "${GREEN}✅ Celery Beat stopped successfully${NC}"
        else
            echo -e "${YELLOW}⚠️  Celery Beat not running (PID file exists but process not found)${NC}"
            rm -f "$pid_file"
        fi
    else
        echo -e "${YELLOW}⚠️  Celery Beat not running (no PID file)${NC}"
    fi
    echo ""
}

# Function to stop monitor
stop_monitor() {
    local pid_file="$PID_DIR/celery_monitor.pid"
    
    echo -e "${BLUE}📊 Stopping Celery Monitor...${NC}"
    
    if [ -f "$pid_file" ]; then
        local pid=$(cat "$pid_file")
        if kill -0 "$pid" 2>/dev/null; then
            echo -e "   📄 Found PID: $pid"
            
            # Send SIGTERM first (graceful shutdown)
            kill -TERM "$pid"
            
            # Wait for graceful shutdown (up to 10 seconds)
            local count=0
            while kill -0 "$pid" 2>/dev/null && [ $count -lt 10 ]; do
                sleep 1
                count=$((count + 1))
                echo -e "   ⏳ Waiting for graceful shutdown... ($count/10)"
            done
            
            # Force kill if still running
            if kill -0 "$pid" 2>/dev/null; then
                echo -e "   ⚠️  Force killing monitor..."
                kill -KILL "$pid"
                sleep 2
            fi
            
            # Remove PID file
            rm -f "$pid_file"
            echo -e "${GREEN}✅ Celery Monitor stopped successfully${NC}"
        else
            echo -e "${YELLOW}⚠️  Celery Monitor not running (PID file exists but process not found)${NC}"
            rm -f "$pid_file"
        fi
    else
        echo -e "${YELLOW}⚠️  Celery Monitor not running (no PID file)${NC}"
    fi
    echo ""
}

# Function to kill all remaining Celery processes
kill_remaining_celery() {
    echo -e "${BLUE}🧹 Cleaning up remaining Celery processes...${NC}"
    
    # Find and kill any remaining Celery processes
    local celery_pids=$(pgrep -f "celery.*worker\|celery.*beat\|celery.*flower" 2>/dev/null || true)
    
    if [ -n "$celery_pids" ]; then
        echo -e "   📄 Found remaining Celery PIDs: $celery_pids"
        echo "$celery_pids" | xargs kill -TERM 2>/dev/null || true
        sleep 3
        echo "$celery_pids" | xargs kill -KILL 2>/dev/null || true
        echo -e "${GREEN}✅ Remaining Celery processes cleaned up${NC}"
    else
        echo -e "${GREEN}✅ No remaining Celery processes found${NC}"
    fi
    echo ""
}

# Main execution
echo -e "${GREEN}🛑 Stopping Distributed Celery Workers${NC}"
echo "=========================================="
echo ""

# Stop all workers
stop_worker "video_processor"
stop_worker "tiktok_poster"
stop_worker "file_manager"
stop_worker "scheduler"
stop_worker "default_worker"
stop_worker "high_priority"

# Stop beat scheduler
stop_beat

# Stop monitor (if running)
stop_monitor

# Clean up any remaining processes
kill_remaining_celery

echo -e "${GREEN}🎉 All workers stopped successfully!${NC}"
echo ""
echo -e "${BLUE}📋 Cleanup Summary:${NC}"
echo "   🎬 Video Processor: Stopped"
echo "   📱 TikTok Poster: Stopped"
echo "   📁 File Manager: Stopped"
echo "   🎯 Scheduler: Stopped"
echo "   ⚡ Default Worker: Stopped"
echo "   🔥 High Priority: Stopped"
echo "   ⏰ Beat Scheduler: Stopped"
echo "   📊 Monitor: Stopped"
echo ""
echo -e "${YELLOW}📝 To start workers again: ./scripts/start_workers.sh${NC}"
echo -e "${YELLOW}📝 To check worker status: ./scripts/check_workers.sh${NC}"
echo "" 