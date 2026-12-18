#!/usr/bin/env bash
# Use bash to run the script.

# Starts the stress workload and keeps it running until interrupted.

# Exit immediately if any command fails.
set -e

# Make sure the script is run as root.
[ "$EUID" -ne 0 ] && echo "PLEASE RUN AS ROOT or with sudo" && exit 1

# Store logs in the shared stress-test directory.
LOG_DIR="/var/log/stress-tests"
# Create the log directory if it does not already exist.
mkdir -p "$LOG_DIR"

# Start CPU stress in the background and write its output to a log file.
stress-ng --cpu 0 --cpu-method matrixprod > "$LOG_DIR/cpu-stress.log" 2>&1 &
# Save the process ID of the CPU stress job.
cpu_stress_job=$!

# Start disk stress in the background and write its output to a log file.
stress-ng --hdd 2 --hdd-bytes 1G > "$LOG_DIR/storage-stress.log" 2>&1 &
# Save the process ID of the storage stress job.
storage_stress_job=$!

# Kill both background stress jobs when the script is interrupted or exits.
trap 'kill "$cpu_stress_job" "$storage_stress_job" 2>/dev/null || true' INT TERM EXIT

# Tell the user the stress jobs are running.
echo "Stress jobs started. Press Ctrl+C to stop them."
# Wait for the CPU stress job so the script stays alive.
wait "$cpu_stress_job"
# Wait for the storage stress job so the script stays alive.
wait "$storage_stress_job"
