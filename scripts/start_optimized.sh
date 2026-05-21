#!/bin/bash
# Optimized startup script for Apollo Hot Wheels API
# Calculates OCR_IMAGE_RESIZE_MAX based on system resources (CPU/RAM)

# Detect OS
OS=$(uname)

if [ "$OS" == "Darwin" ]; then
    # macOS
    CPUS=$(sysctl -n hw.ncpu)
    MEM_BYTES=$(sysctl -n hw.memsize)
    MEM_GB=$((MEM_BYTES / 1024 / 1024 / 1024))
elif [ "$OS" == "Linux" ]; then
    # Linux
    CPUS=$(nproc)
    MEM_KB=$(grep MemTotal /proc/meminfo | awk '{print $2}')
    MEM_GB=$((MEM_KB / 1024 / 1024))
else
    # Default fallback
    CPUS=4
    MEM_GB=8
fi

echo "Detected System Resources: CPU=$CPUS, RAM=${MEM_GB}GB"

# Calculation Logic for OCR_IMAGE_RESIZE_MAX
# Baseline: 1560 (Standard performance balance, recommended for Mac Mini class)
RESIZE_MAX=1560

if [ "$MEM_GB" -le 8 ]; then
    # Mid/Low-end machine
    RESIZE_MAX=1280
fi

if [ "$MEM_GB" -le 4 ]; then
    # Very low-end machine
    RESIZE_MAX=800
fi

echo "Setting OCR_IMAGE_RESIZE_MAX=$RESIZE_MAX"
export OCR_IMAGE_RESIZE_MAX=$RESIZE_MAX

# Start the API server using the virtual environment's python
cd "$(dirname "$0")/.."
./venv/bin/python3 -m uvicorn src.main:app --host 0.0.0.0 --port 8000
