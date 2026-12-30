#!/usr/bin/env bash
# Stop every copy of Pitot running on this Mac: the app, the worker and the shared link.
pkill -f "eidact.api:app" 2>/dev/null && echo "Stopped the app" || echo "The app wasn't running"
pkill -f "eidact.worker" 2>/dev/null && echo "Stopped the worker" || echo "The worker wasn't running"
pkill -f "cloudflared tunnel --url http://localhost:8000" 2>/dev/null && echo "Stopped the link" || echo "No link was running"
exit 0
