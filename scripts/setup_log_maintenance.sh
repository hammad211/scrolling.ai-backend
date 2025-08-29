#!/bin/bash

# Setup Script for Automatic Celery Log Maintenance
# This script sets up cron jobs for automatic log rotation and cleanup

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Configuration
BASE_DIR="/var/www/scrolling.ai-backend"
SCRIPT_PATH="$BASE_DIR/scripts/manage_logs.sh"
CRON_USER="www-data"  # Change this to your web server user

echo -e "${BLUE}🔧 Setting up Automatic Celery Log Maintenance${NC}"
echo "=============================================="
echo ""

# Check if script exists
if [ ! -f "$SCRIPT_PATH" ]; then
    echo -e "${RED}❌ Log management script not found: $SCRIPT_PATH${NC}"
    exit 1
fi

# Make sure script is executable
chmod +x "$SCRIPT_PATH"
echo -e "${GREEN}✅ Made log management script executable${NC}"

# Create cron job entries
CRON_JOBS="
# Celery Log Maintenance - Auto-generated
# Rotate logs daily at 2 AM
0 2 * * * $SCRIPT_PATH rotate >/dev/null 2>&1

# Clean old archives weekly on Sunday at 3 AM
0 3 * * 0 $SCRIPT_PATH clean >/dev/null 2>&1

# Compress archives monthly on the 1st at 4 AM
0 4 1 * * $SCRIPT_PATH compress >/dev/null 2>&1

# Generate weekly status report on Monday at 9 AM
0 9 * * 1 $SCRIPT_PATH analyze > $BASE_DIR/logs/weekly_report.log 2>&1
"

# Function to setup cron for user
setup_cron() {
    local user=$1
    
    echo -e "${YELLOW}Setting up cron jobs for user: $user${NC}"
    
    # Create temporary cron file
    local temp_cron=$(mktemp)
    
    # Get existing crontab (if any)
    if crontab -u "$user" -l >/dev/null 2>&1; then
        crontab -u "$user" -l > "$temp_cron"
        echo "" >> "$temp_cron"  # Add blank line
    fi
    
    # Add our cron jobs
    echo "$CRON_JOBS" >> "$temp_cron"
    
    # Install new crontab
    if crontab -u "$user" "$temp_cron"; then
        echo -e "${GREEN}✅ Cron jobs installed for user: $user${NC}"
    else
        echo -e "${RED}❌ Failed to install cron jobs for user: $user${NC}"
        rm -f "$temp_cron"
        return 1
    fi
    
    # Clean up
    rm -f "$temp_cron"
    
    echo ""
    echo -e "${CYAN}📋 Installed cron jobs:${NC}"
    echo "  - Daily log rotation at 2:00 AM"
    echo "  - Weekly cleanup on Sunday at 3:00 AM"
    echo "  - Monthly compression on 1st at 4:00 AM"
    echo "  - Weekly status report on Monday at 9:00 AM"
}

# Try to setup for current user first
if setup_cron "$(whoami)"; then
    echo ""
    echo -e "${GREEN}🎉 Log maintenance setup completed!${NC}"
else
    echo -e "${YELLOW}⚠️  Failed to setup for current user, trying $CRON_USER...${NC}"
    
    if id "$CRON_USER" >/dev/null 2>&1; then
        if setup_cron "$CRON_USER"; then
            echo ""
            echo -e "${GREEN}🎉 Log maintenance setup completed for $CRON_USER!${NC}"
        else
            echo -e "${RED}❌ Failed to setup cron jobs${NC}"
            exit 1
        fi
    else
        echo -e "${RED}❌ User $CRON_USER does not exist${NC}"
        exit 1
    fi
fi

echo ""
echo -e "${BLUE}📝 Manual Commands:${NC}"
echo "  View logs status:    $SCRIPT_PATH status"
echo "  Rotate logs now:     $SCRIPT_PATH rotate"
echo "  Clean archives:      $SCRIPT_PATH clean"
echo "  View recent errors:  $SCRIPT_PATH errors"
echo "  Tail worker logs:    $SCRIPT_PATH tail [worker_name]"
echo "  Analyze logs:        $SCRIPT_PATH analyze"
echo ""

echo -e "${YELLOW}📋 To verify cron installation:${NC}"
echo "  crontab -l"
echo ""

echo -e "${YELLOW}📋 To remove cron jobs (if needed):${NC}"
echo "  crontab -e  # Then manually remove the lines"
echo ""

# Create logs directory structure
mkdir -p "$BASE_DIR/logs/workers"
mkdir -p "$BASE_DIR/logs/archive"

# Set proper permissions
chmod 755 "$BASE_DIR/logs"
chmod 755 "$BASE_DIR/logs/workers"
chmod 755 "$BASE_DIR/logs/archive"

echo -e "${GREEN}✅ Created log directory structure${NC}"
echo -e "${GREEN}✅ Setup complete!${NC}" 