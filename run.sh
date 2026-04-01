#!/usr/bin/env bash
# Wrapper script - runs all Python scripts inside the virtual environment.
set -e
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
VENV="$SCRIPT_DIR/.venv"

if [ ! -d "$VENV" ]; then
    echo "Creating virtual environment..."
    python3 -m venv "$VENV"
    "$VENV/bin/pip" install -q -r "$SCRIPT_DIR/requirements.txt"
fi

source "$VENV/bin/activate"

case "${1:-help}" in
    setup)      python3 "$SCRIPT_DIR/01_setup.py" ;;
    workload)   python3 "$SCRIPT_DIR/02_workload.py" ;;
    bg)         shift; python3 "$SCRIPT_DIR/03_blue_green.py" "$@" ;;
    analyze)    python3 "$SCRIPT_DIR/04_analyze.py" ;;
    cleanup)    shift; python3 "$SCRIPT_DIR/05_cleanup.py" "$@" ;;
    *)
        echo "Usage: ./run.sh <command>"
        echo ""
        echo "Commands:"
        echo "  setup                Create RDS instances + load test data"
        echo "  workload             Start continuous read/write workload"
        echo "  bg create            Create blue/green deployment"
        echo "  bg switchover        Perform switchover"
        echo "  bg all               Create + switchover"
        echo "  bg status            Check BG deployment status"
        echo "  analyze              Generate impact report"
        echo "  cleanup [--yes]      Delete all test resources"
        ;;
esac
