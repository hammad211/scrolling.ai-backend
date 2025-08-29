#!/bin/bash

# Simplified Log Management for PM2 + Celery
# Works with PM2's built-in log rotation

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color

# Auto-detect environment paths
SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
BASE_DIR=$(dirname "$SCRIPT_DIR")
LOG_DIR="$BASE_DIR/logs/workers"
ARCHIVE_DIR="$BASE_DIR/logs/archive"

# Worker names
WORKERS=("celery-video-processing" "celery-tiktok-posting" "celery-file-management" "celery-default" "celery-scheduler" "celery-high-priority" "celery-beat")

# Create directories if they don't exist
mkdir -p "$LOG_DIR" "$ARCHIVE_DIR"

# Function to display usage
usage() {
    echo -e "${BLUE}PM2 + Celery Log Manager${NC}"
    echo "=============================================="
    echo ""
    echo -e "${CYAN}Usage: $0 {status|errors|tail|flush|help}${NC}"
    echo ""
    echo "Commands:"
    echo "  status    - Show log file status"
    echo "  errors    - Extract recent error lines"
    echo "  tail      - Tail specific worker log"
    echo "  flush     - Clean up old logs manually"
    echo "  help      - Show this help"
    echo ""
    echo "Examples:"
    echo "  $0 status                     # Show all log status"
    echo "  $0 errors                     # Show recent errors"
    echo "  $0 tail celery-video-processing  # Tail specific log"
    echo ""
    echo "Note: PM2 handles automatic log rotation. Use 'pm2 logs' for real-time viewing."
}

# Function to show log status
show_status() {
    echo -e "${BLUE}📋 Celery Worker Log Status${NC}"
    echo "=============================================="
    echo ""
    
    printf "%-25s %-10s %-15s %-20s %-10s\n" "Worker" "Status" "Size" "Last Modified" "Lines"
    printf "%-25s %-10s %-15s %-20s %-10s\n" "-----" "------" "----" "-------------" "-----"
    
    for worker in "${WORKERS[@]}"; do
        local log_file="$LOG_DIR/${worker}.log"
        local status="Missing"
        local size="0B"
        local modified="N/A"
        local lines=0
        
        if [ -f "$log_file" ]; then
            status="Active"
            size=$(du -h "$log_file" | cut -f1)
            modified=$(stat -c "%Y" "$log_file" | xargs -I {} date -d @{} "+%Y-%m-%d %H:%M")
            lines=$(wc -l < "$log_file" 2>/dev/null || echo "0")
        fi
        
        printf "%-25s %-10s %-15s %-20s %-10s\n" "$worker" "$status" "$size" "$modified" "$lines"
    done
    
    echo ""
    echo -e "${BLUE}📊 Summary:${NC}"
    
    local active_logs=0
    local total_size=0
    
    for worker in "${WORKERS[@]}"; do
        local log_file="$LOG_DIR/${worker}.log"
        if [ -f "$log_file" ]; then
            active_logs=$((active_logs + 1))
            local file_size=$(stat -c%s "$log_file" 2>/dev/null || echo "0")
            total_size=$((total_size + file_size))
        fi
    done
    
    local human_size=$(numfmt --to=iec-i --suffix=B "$total_size" 2>/dev/null || echo "${total_size}B")
    
    echo "  Active logs: $active_logs/${#WORKERS[@]}"
    echo "  Total size: $human_size"
    echo "  Archive dir: $ARCHIVE_DIR"
    
    # Count archived logs
    local archived_logs=0
    if [ -d "$ARCHIVE_DIR" ]; then
        archived_logs=$(find "$ARCHIVE_DIR" -name "*.log*" 2>/dev/null | wc -l || echo "0")
    fi
    echo "  Archived logs: $archived_logs"
    
    echo ""
    echo -e "${CYAN}💡 PM2 Commands:${NC}"
    echo "  pm2 logs                      # View all logs in real-time"
    echo "  pm2 logs [worker-name]        # View specific worker logs"
    echo "  pm2 flush                     # Clear all PM2 logs"
    echo "  pm2 reloadLogs               # Reload log configuration"
}

# Function to extract errors
show_errors() {
    local lines=${1:-100}
    
    echo -e "${BLUE}🚨 Recent Errors (last $lines lines)${NC}"
    echo "=============================================="
    echo ""
    
    local total_errors=0
    
    for worker in "${WORKERS[@]}"; do
        local log_file="$LOG_DIR/${worker}.log"
        if [ -f "$log_file" ]; then
            echo -e "${CYAN}📄 $worker:${NC}"
            
            local errors=$(tail -n "$lines" "$log_file" | grep -i "error\|exception\|failed\|traceback" | head -10)
            if [ -n "$errors" ]; then
                echo "$errors" | while read -r line; do
                    echo -e "  ${RED}$line${NC}"
                done
                local error_count=$(echo "$errors" | wc -l)
                total_errors=$((total_errors + error_count))
            else
                echo -e "  ${GREEN}No recent errors${NC}"
            fi
            echo ""
        fi
    done
    
    if [ "$total_errors" -eq 0 ]; then
        echo -e "${GREEN}✅ No errors found in recent logs!${NC}"
    else
        echo -e "${YELLOW}⚠️  Total errors found: $total_errors${NC}"
    fi
}

# Function to tail specific log
tail_log() {
    local worker=$1
    local lines=${2:-50}
    
    if [ -z "$worker" ]; then
        echo -e "${YELLOW}Available workers:${NC}"
        for w in "${WORKERS[@]}"; do
            echo "  - $w"
        done
        echo ""
        read -p "Select worker to tail: " worker
    fi
    
    if [[ " ${WORKERS[@]} " =~ " ${worker} " ]]; then
        local log_file="$LOG_DIR/${worker}.log"
        
        if [ -f "$log_file" ]; then
            echo -e "${BLUE}📄 Tailing $worker (last $lines lines)${NC}"
            echo "=============================================="
            echo "Press Ctrl+C to stop"
            echo ""
            
            tail -n "$lines" -f "$log_file"
        else
            echo -e "${RED}❌ Log file not found: $log_file${NC}"
            echo -e "${YELLOW}💡 Use 'pm2 logs $worker' for PM2 managed logs${NC}"
        fi
    else
        echo -e "${RED}❌ Worker not found: $worker${NC}"
        echo -e "${YELLOW}Available workers: ${WORKERS[*]}${NC}"
    fi
}

# Function to flush old logs
flush_logs() {
    echo -e "${BLUE}🧹 Flushing Old Logs${NC}"
    echo "=============================================="
    echo ""
    
    echo -e "${YELLOW}This will remove old archived logs (>30 days)${NC}"
    read -p "Continue? (y/N): " -n 1 -r
    echo ""
    
    if [[ $REPLY =~ ^[Yy]$ ]]; then
        local cleaned=0
        
        # Remove old archived logs
        if [ -d "$ARCHIVE_DIR" ]; then
            echo -e "${YELLOW}Cleaning archived logs...${NC}"
            cleaned=$(find "$ARCHIVE_DIR" -name "*.log*" -mtime +30 -delete -print | wc -l)
        fi
        
        echo -e "${GREEN}✅ Cleaned $cleaned old log files${NC}"
        echo ""
        echo -e "${CYAN}💡 To flush current PM2 logs: pm2 flush${NC}"
        echo -e "${CYAN}💡 To reload PM2 logs: pm2 reloadLogs${NC}"
    else
        echo -e "${YELLOW}Operation cancelled${NC}"
    fi
}

# Main script logic
case "${1:-status}" in
    "status")
        show_status
        ;;
    "errors")
        show_errors "$2"
        ;;
    "tail")
        tail_log "$2" "$3"
        ;;
    "flush")
        flush_logs
        ;;
    "help"|"-h"|"--help")
        usage
        ;;
    *)
        echo -e "${RED}❌ Unknown command: $1${NC}"
        echo ""
        usage
        exit 1
        ;;
esac 