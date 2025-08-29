#!/bin/bash

# Simple Log Setup Script for PM2 + Celery
# Initializes log directories and configures PM2 log rotation

set -e

# Colors for output
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Auto-detect paths
SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
BASE_DIR=$(dirname "$SCRIPT_DIR")
LOG_DIR="$BASE_DIR/logs/workers"
ARCHIVE_DIR="$BASE_DIR/logs/archive"

echo -e "${BLUE}🔧 Setting Up PM2 + Celery Logging${NC}"
echo "=============================================="
echo ""

# Create log directories
echo -e "${YELLOW}Creating log directories...${NC}"
mkdir -p "$LOG_DIR"
mkdir -p "$ARCHIVE_DIR"
echo -e "${GREEN}✅ Created log directories${NC}"

# Configure PM2 log rotation
echo -e "${YELLOW}Configuring PM2 log rotation...${NC}"

# Install PM2 log rotation module if not installed
if ! pm2 list | grep -q "pm2-logrotate" 2>/dev/null; then
    echo -e "${YELLOW}Installing PM2 log rotation module...${NC}"
    pm2 install pm2-logrotate || echo -e "${YELLOW}⚠️  PM2 not available or module already configured${NC}"
fi

# Configure PM2 logrotate settings
echo -e "${YELLOW}Setting PM2 log rotation configuration...${NC}"

# Set log rotation to occur daily with 100MB max size
pm2 set pm2-logrotate:max_size 100M || true
pm2 set pm2-logrotate:retain 7 || true
pm2 set pm2-logrotate:compress true || true
pm2 set pm2-logrotate:dateFormat 'YYYY-MM-DD_HH-mm-ss' || true
pm2 set pm2-logrotate:workerInterval 3600 || true
pm2 set pm2-logrotate:rotateInterval '0 0 * * *' || true

echo -e "${GREEN}✅ Configured PM2 log rotation${NC}"

# Set permissions
echo -e "${YELLOW}Setting log directory permissions...${NC}"
chmod 755 "$LOG_DIR" "$ARCHIVE_DIR"
echo -e "${GREEN}✅ Set permissions${NC}"

echo ""
echo -e "${GREEN}🎉 Log setup completed!${NC}"
echo ""
echo -e "${BLUE}📋 Summary:${NC}"
echo "  • Log directory: $LOG_DIR"
echo "  • Archive directory: $ARCHIVE_DIR"
echo "  • PM2 log rotation: Enabled (100MB max, 7 days retention)"
echo "  • Compression: Enabled"
echo ""
echo -e "${BLUE}🚀 Next steps:${NC}"
echo "  1. Start workers: pm2 start ecosystem.config.js"
echo "  2. Check status: pm2 list"
echo "  3. View logs: pm2 logs"
echo "  4. Monitor: pm2 monit"
echo "" 