#!/usr/bin/env bash
# Use bash to run the script.

# Captures monitoring data while the stress workload is running.

# Exit immediately if any command fails.
set -e

# Make sure the script is run as root.
[ "$EUID" -ne 0 ] && echo "PLEASE RUN AS ROOT or with sudo" && exit 1
# Install mtr if it is missing.
[ -z "$(command -v mtr)" ] && dnf install -y mtr
# Install procps-ng if vmstat is missing.
[ -z "$(command -v vmstat)" ] && dnf install -y procps-ng
# Install sysstat if mpstat is missing.
[ -z "$(command -v mpstat)" ] && dnf install -y sysstat
# Install dstat if it is missing.
[ -z "$(command -v dstat)" ] && dnf install -y dstat
# Install sysstat if iostat is missing.
[ -z "$(command -v iostat)" ] && dnf install -y sysstat
# Install perf if it is missing.
[ -z "$(command -v perf)" ] && dnf install -y perf

# Store logs in the shared stress-test directory.
LOG_DIR="/var/log/stress-tests"
# Create the log directory if it does not already exist.
mkdir -p "$LOG_DIR"

# Run each timed command for 300 seconds.
RUNTIME=300

# Capture path information to the public DNS server.
mtr --report --report-cycles 10 8.8.8.8 > "$LOG_DIR/network-path-stats.log" 2>&1

# Start vmstat in the background and log its output.
vmstat 1 "$RUNTIME" > "$LOG_DIR/vmstat.log" 2>&1 &
# Save the process ID of the vmstat job.
vmstat_job=$!

# Start mpstat in the background and log its output.
mpstat -P ALL -I SUM 1 "$RUNTIME" > "$LOG_DIR/mpstat.log" 2>&1 &
# Save the process ID of the mpstat job.
mpstat_job=$!

# Start dstat in the background and write CSV output.
dstat -tcdngy --output "$LOG_DIR/dstat.csv" 1 "$RUNTIME" > /dev/null 2>&1 &
# Save the process ID of the dstat job.
dstat_job=$!

# Start iostat in the background and log disk statistics.
iostat -dx 1 "$RUNTIME" > "$LOG_DIR/iostat.log" 2>&1 &
# Save the process ID of the iostat job.
iostat_job=$!

# Start perf stat in the background and log performance counters.
perf stat -a -o "$LOG_DIR/perf-stat.log" -- sleep "$RUNTIME" > /dev/null 2>&1 &
# Save the process ID of the perf stat job.
perf_stat_job=$!

# Start perf sched record in the background and save the raw capture.
perf sched record -o "$LOG_DIR/perf-sched.data" -- sleep "$RUNTIME" > /dev/null 2>&1 &
# Save the process ID of the perf sched job.
perf_sched_job=$!

# Start perf record in the background and save the raw capture.
perf record -F 99 -a -g -o "$LOG_DIR/perf-record.data" -- sleep "$RUNTIME" > /dev/null 2>&1 &
# Save the process ID of the perf record job.
perf_record_job=$!

# Allow the script to continue if a background job exits non-zero.
set +e
# Wait for vmstat to finish.
wait "$mpstat_job"
# Wait for mpstat to finish.
wait "$dstat_job"
# Wait for dstat to finish.
wait "$iostat_job"
# Wait for iostat to finish.
wait "$perf_stat_job"
# Wait for perf stat to finish.
wait "$perf_sched_job"
# Wait for perf sched to finish.
wait "$perf_record_job"
# Wait for perf record to finish.

# Re-enable immediate exit for any later failures.
perf report -i "$LOG_DIR/perf-record.data" --stdio > "$LOG_DIR/perf-report.txt" 2>&1 || true
perf sched latency -i "$LOG_DIR/perf-sched.data" > "$LOG_DIR/perf-sched-latency.txt" 2>&1 || true
# Convert the raw perf record capture into a text report, but do not fail the script if report generation fails.
perf report -i "$LOG_DIR/perf-record.data" --stdio > "$LOG_DIR/perf-report.txt" 2>&1 || true
# Convert the raw perf sched capture into a text report, but do not fail the script if report generation fails.
perf sched latency -i "$LOG_DIR/perf-sched.data" > "$LOG_DIR/perf-sched-latency.txt" 2>&1 || true
: > "$COMBINED_LOG"
# Create the combined text log file.
COMBINED_LOG="$LOG_DIR/combined-logs.txt"
# Empty the combined log before filling it.
if command -v hexdump >/dev/null 2>&1; then
	{
# If hexdump exists, append readable dumps of the raw perf data files.
if command -v hexdump >/dev/null 2>&1; then
	{
		# Mark the perf record dump section.
		echo "===== perf-record.data (hexdump) ====="
		# Dump the raw perf record file as hex text.
		hexdump -C "$LOG_DIR/perf-record.data"
		# Add a blank line between sections.
		echo
		# Mark the perf sched dump section.
		echo "===== perf-sched.data (hexdump) ====="
		# Dump the raw perf sched file as hex text.
		hexdump -C "$LOG_DIR/perf-sched.data"
		# Add a blank line between sections.
		echo
	} >> "$COMBINED_LOG"
for file in "$LOG_DIR"/*
do
# Walk every file in the log directory.
	if [ -f "$file" ] && [[ "$file" != *.data ]] && [[ "$file" != "$COMBINED_LOG" ]]; then
		{
	# Skip raw binary perf data files and skip the combined log itself.
			echo "===== $(basename "$file") ====="
			cat "$file"
			# Print a header with the file name.
			echo
			# Append the file contents.
		} >> "$COMBINED_LOG"
			# Add a blank line between files.
	fi
done

echo "Monitoring logs written to $LOG_DIR"

# Tell the user where the monitoring data was written.
