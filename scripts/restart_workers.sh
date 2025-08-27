#!/bin/bash

# Distributed Celery Workers Restart Script
# This script stops and then starts all Celery workers

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Configuration
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"

echo -e "${GREEN}🔄 Restarting Distributed Celery Workers${NC}"
echo "=========================================="
echo ""

# Stop all workers
echo -e "${BLUE}🛑 Stopping all workers...${NC}"
"$SCRIPT_DIR/stop_workers.sh"

# Wait a moment for cleanup
echo -e "${YELLOW}⏳ Waiting for cleanup...${NC}"
sleep 5

# Start all workers
echo -e "${BLUE}🚀 Starting all workers...${NC}"
"$SCRIPT_DIR/start_workers.sh"

echo -e "${GREEN}🎉 Workers restarted successfully!${NC}"
echo ""
echo -e "${YELLOW}📝 To check status: ./scripts/check_workers.sh${NC}"
echo "" 