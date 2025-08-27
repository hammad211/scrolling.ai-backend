#!/bin/bash

# Distributed Celery Workers Status Check Script
# This script checks the status of all Celery workers and provides monitoring information

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
PURPLE='\033[0;35m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color

# Configuration
PROJECT_DIR="/home/hp/OptimaGeeks/scrolling.ai-backend"
PID_DIR="$PROJECT_DIR/pids"
LOG_DIR="$PROJECT_DIR/logs"

# Function to check worker status
check_worker() {
    local worker_name=$1
    local queue=$2
    local pid_file="$PID_DIR/${worker_name}.pid"
    local log_file="$LOG_DIR/${worker_name}.log"
    
    echo -e "${BLUE}🔍 Checking $worker_name worker...${NC}"
    
    if [ -f "$pid_file" ]; then
        local pid=$(cat "$pid_file")
        if kill -0 "$pid" 2>/dev/null; then
            echo -e "   ${GREEN}✅ Status: Running${NC}"
            echo -e "   📄 PID: $pid"
            echo -e "   📋 Queue: $queue"
            
            # Get process info
            local cpu_usage=$(ps -p "$pid" -o %cpu= 2>/dev/null | tr -d ' ')
            local mem_usage=$(ps -p "$pid" -o %mem= 2>/dev/null | tr -d ' ')
            local uptime=$(ps -p "$pid" -o etime= 2>/dev/null | tr -d ' ')
            
            if [ -n "$cpu_usage" ]; then
                echo -e "   💻 CPU: ${cpu_usage}%"
            fi
            if [ -n "$mem_usage" ]; then
                echo -e "   🧠 Memory: ${mem_usage}%"
            fi
            if [ -n "$uptime" ]; then
                echo -e "   ⏱️  Uptime: $uptime"
            fi
            
            # Check log file
            if [ -f "$log_file" ]; then
                local log_size=$(du -h "$log_file" | cut -f1)
                local last_log=$(tail -n 1 "$log_file" 2>/dev/null | cut -c1-80)
                echo -e "   📁 Log size: $log_size"
                if [ -n "$last_log" ]; then
                    echo -e "   📝 Last log: $last_log..."
                fi
            fi
            
            return 0
        else
            echo -e "   ${RED}❌ Status: Dead (PID file exists but process not found)${NC}"
            echo -e "   📄 PID: $pid (stale)"
            return 1
        fi
    else
        echo -e "   ${YELLOW}⚠️  Status: Not running (no PID file)${NC}"
        return 1
    fi
    echo ""
}

# Function to check beat scheduler
check_beat() {
    local pid_file="$PID_DIR/celery_beat.pid"
    local log_file="$LOG_DIR/celery_beat.log"
    
    echo -e "${BLUE}⏰ Checking Celery Beat scheduler...${NC}"
    
    if [ -f "$pid_file" ]; then
        local pid=$(cat "$pid_file")
        if kill -0 "$pid" 2>/dev/null; then
            echo -e "   ${GREEN}✅ Status: Running${NC}"
            echo -e "   📄 PID: $pid"
            
            # Get process info
            local uptime=$(ps -p "$pid" -o etime= 2>/dev/null | tr -d ' ')
            if [ -n "$uptime" ]; then
                echo -e "   ⏱️  Uptime: $uptime"
            fi
            
            # Check log file
            if [ -f "$log_file" ]; then
                local log_size=$(du -h "$log_file" | cut -f1)
                echo -e "   📁 Log size: $log_size"
            fi
            
            return 0
        else
            echo -e "   ${RED}❌ Status: Dead (PID file exists but process not found)${NC}"
            return 1
        fi
    else
        echo -e "   ${YELLOW}⚠️  Status: Not running (no PID file)${NC}"
        return 1
    fi
    echo ""
}

# Function to check monitor
check_monitor() {
    local pid_file="$PID_DIR/celery_monitor.pid"
    local log_file="$LOG_DIR/celery_monitor.log"
    
    echo -e "${BLUE}📊 Checking Celery Monitor...${NC}"
    
    if [ -f "$pid_file" ]; then
        local pid=$(cat "$pid_file")
        if kill -0 "$pid" 2>/dev/null; then
            echo -e "   ${GREEN}✅ Status: Running${NC}"
            echo -e "   📄 PID: $pid"
            echo -e "   🌐 Web interface: http://localhost:5555"
            
            # Check if port is listening
            if netstat -tlnp 2>/dev/null | grep -q ":5555 "; then
                echo -e "   🔌 Port 5555: Listening"
            else
                echo -e "   ⚠️  Port 5555: Not listening"
            fi
            
            return 0
        else
            echo -e "   ${RED}❌ Status: Dead (PID file exists but process not found)${NC}"
            return 1
        fi
    else
        echo -e "   ${YELLOW}⚠️  Status: Not running (no PID file)${NC}"
        return 1
    fi
    echo ""
}

# Function to check Redis connectivity
check_redis() {
    echo -e "${BLUE}🔴 Checking Redis connectivity...${NC}"
    
    if command -v redis-cli >/dev/null 2>&1; then
        if redis-cli ping >/dev/null 2>&1; then
            echo -e "   ${GREEN}✅ Redis: Connected${NC}"
            
            # Get Redis info
            local redis_info=$(redis-cli info 2>/dev/null | grep -E "^(redis_version|connected_clients|used_memory_human|uptime_in_seconds)" | head -4)
            if [ -n "$redis_info" ]; then
                echo -e "   📊 Redis Info:"
                echo "$redis_info" | while read line; do
                    echo -e "      $line"
                done
            fi
        else
            echo -e "   ${RED}❌ Redis: Connection failed${NC}"
        fi
    else
        echo -e "   ${YELLOW}⚠️  Redis: redis-cli not found${NC}"
    fi
    echo ""
}

# Function to check system resources
check_system_resources() {
    echo -e "${BLUE}💻 Checking system resources...${NC}"
    
    # CPU usage
    local cpu_usage=$(top -bn1 | grep "Cpu(s)" | awk '{print $2}' | cut -d'%' -f1)
    echo -e "   💻 CPU Usage: ${cpu_usage}%"
    
    # Memory usage
    local mem_info=$(free -m | grep Mem)
    local mem_total=$(echo $mem_info | awk '{print $2}')
    local mem_used=$(echo $mem_info | awk '{print $3}')
    local mem_percent=$((mem_used * 100 / mem_total))
    echo -e "   🧠 Memory Usage: ${mem_percent}% (${mem_used}MB / ${mem_total}MB)"
    
    # Disk usage
    local disk_usage=$(df -h / | tail -1 | awk '{print $5}' | cut -d'%' -f1)
    echo -e "   💾 Disk Usage: ${disk_usage}%"
    
    # Load average
    local load_avg=$(uptime | awk -F'load average:' '{print $2}' | awk '{print $1}' | cut -d',' -f1)
    echo -e "   📈 Load Average: $load_avg"
    echo ""
}

# Function to check Celery queue status
check_celery_queues() {
    echo -e "${BLUE}📋 Checking Celery queues...${NC}"
    
    cd "$PROJECT_DIR"
    source venv/bin/activate
    
    # Get queue info using Celery inspect
    local queue_info=$(celery -A scrolling_ai inspect active_queues 2>/dev/null || echo "Failed to get queue info")
    
    if [ "$queue_info" != "Failed to get queue info" ]; then
        echo -e "   ${GREEN}✅ Queue inspection successful${NC}"
        echo "$queue_info" | while read line; do
            echo -e "      $line"
        done
    else
        echo -e "   ${YELLOW}⚠️  Queue inspection failed (no workers running?)${NC}"
    fi
    echo ""
}

# Function to get summary statistics
get_summary() {
    local total_workers=6
    local running_workers=0
    local dead_workers=0
    
    # Count worker status
    for worker in video_processor tiktok_poster file_manager scheduler default_worker high_priority; do
        local pid_file="$PID_DIR/${worker}.pid"
        if [ -f "$pid_file" ]; then
            local pid=$(cat "$pid_file")
            if kill -0 "$pid" 2>/dev/null; then
                running_workers=$((running_workers + 1))
            else
                dead_workers=$((dead_workers + 1))
            fi
        fi
    done
    
    echo -e "${PURPLE}📊 Summary Statistics${NC}"
    echo "=========================================="
    echo -e "   🎬 Total Workers: $total_workers"
    echo -e "   ${GREEN}✅ Running Workers: $running_workers${NC}"
    echo -e "   ${RED}❌ Dead Workers: $dead_workers${NC}"
    echo -e "   ${YELLOW}⚠️  Missing Workers: $((total_workers - running_workers - dead_workers))${NC}"
    
    # Calculate health percentage
    local health_percent=$((running_workers * 100 / total_workers))
    if [ $health_percent -ge 80 ]; then
        echo -e "   ${GREEN}🏥 System Health: $health_percent% (Excellent)${NC}"
    elif [ $health_percent -ge 60 ]; then
        echo -e "   ${YELLOW}🏥 System Health: $health_percent% (Good)${NC}"
    elif [ $health_percent -ge 40 ]; then
        echo -e "   ${YELLOW}🏥 System Health: $health_percent% (Fair)${NC}"
    else
        echo -e "   ${RED}🏥 System Health: $health_percent% (Poor)${NC}"
    fi
    echo ""
}

# Main execution
echo -e "${GREEN}🔍 Distributed Celery Workers Status Check${NC}"
echo "=========================================="
echo ""

# Check system resources
check_system_resources

# Check Redis connectivity
check_redis

# Check all workers
check_worker "video_processor" "video_processing"
check_worker "tiktok_poster" "tiktok_posting"
check_worker "file_manager" "file_management"
check_worker "scheduler" "scheduler"
check_worker "default_worker" "default"
check_worker "high_priority" "high_priority"

# Check beat scheduler
check_beat

# Check monitor
check_monitor

# Check Celery queues
check_celery_queues

# Get summary
get_summary

echo -e "${CYAN}📝 Quick Commands:${NC}"
echo -e "   🚀 Start workers: ./scripts/start_workers.sh"
echo -e "   🛑 Stop workers: ./scripts/stop_workers.sh"
echo -e "   🔄 Restart workers: ./scripts/restart_workers.sh"
echo -e "   📊 Monitor web: http://localhost:5555 (if running)"
echo "" 