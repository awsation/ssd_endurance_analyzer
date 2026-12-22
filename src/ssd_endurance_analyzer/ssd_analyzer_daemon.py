#!/usr/bin/env python3
"""
SSD Endurance Analyzer Daemon

A daemon script that executes smartctl, compares it against the last run,
and generates an endurance report, keeping only the last two reports.
"""

import argparse
import datetime
import subprocess
import sys
import shutil
from pathlib import Path

from ssd_endurance_analyzer.analyzer_core import (
    AnalysisOptions,
    analyze_snapshot_files,
)


def run_smartctl(device: str) -> str:
    """Run smartctl -j -a on the given device and return the JSON output."""
    try:
        # Assuming we are running as root or have proper permissions
        result = subprocess.run(
            ['smartctl', '-j', '-a', device],
            capture_output=True,
            text=True,
            check=True
        )
        return result.stdout
    except subprocess.CalledProcessError as e:
        print(f"Error running smartctl: {e}", file=sys.stderr)
        if e.stdout:
            print(f"stdout: {e.stdout}", file=sys.stderr)
        if e.stderr:
            print(f"stderr: {e.stderr}", file=sys.stderr)
        sys.exit(1)
    except FileNotFoundError:
        print(
            "Error: smartctl not found. Please install smartmontools.",
            file=sys.stderr
        )
        sys.exit(1)


def rotate_reports(log_dir: Path, keep_count: int = 2):
    """Keep only the latest `keep_count` report files, delete the rest."""
    reports = [
        p for p in log_dir.glob('report-*')
        if p.suffix in ('.txt', '.json')
    ]
    # Sort by modification time, oldest first
    reports.sort(key=lambda p: p.stat().st_mtime)

    if len(reports) > keep_count:
        files_to_delete = reports[:-keep_count]
        for f in files_to_delete:
            try:
                f.unlink()
                print(f"Deleted old report: {f}")
            except OSError as e:
                print(f"Warning: Failed to delete {f}: {e}", file=sys.stderr)


def _parse_args():
    """Parse and return CLI arguments."""
    parser = argparse.ArgumentParser(
        description="SSD Endurance Analyzer Daemon"
    )
    parser.add_argument(
        '--device', required=True,
        help="Device to analyze (e.g., /dev/nvme0n1)"
    )
    parser.add_argument(
        '--host-lba-size', type=float,
        help='Host LBA size in KB (default: 512.0 for NVMe, 0.512 for SATA)'
    )
    parser.add_argument(
        '--flash-lba-size', type=float,
        help='Flash LBA size in KB (default: 512.0 for NVMe, 32.0 for SATA)'
    )
    parser.add_argument(
        '--rated-pe-cycles', required=True, type=int,
        help='Manufacturer rated P/E cycles'
    )
    parser.add_argument(
        '--capacity', type=float,
        help='Drive capacity in GB (optional)'
    )
    parser.add_argument(
        '--state-dir', type=Path,
        default=Path('/var/lib/ssd-analyzer'),
        help='Directory to store state (default: /var/lib/ssd-analyzer)'
    )
    parser.add_argument(
        '--log-dir', type=Path,
        default=Path('/var/log/ssd-analyzer'),
        help='Directory to store reports (default: /var/log/ssd-analyzer)'
    )
    parser.add_argument(
        '--format', choices=['text', 'json'], default='text',
        help='Report output format (default: text)'
    )
    return parser.parse_args()


def main():
    """Entry point for the SSD endurance analyzer daemon."""
    args = _parse_args()

    args.state_dir.mkdir(parents=True, exist_ok=True)
    args.log_dir.mkdir(parents=True, exist_ok=True)

    state_file = args.state_dir / 'last_smart_snapshot.txt'
    temp_snapshot_file = args.state_dir / 'current_snapshot.tmp'

    print(f"Running smartctl for device {args.device}...")
    current_snapshot_text = run_smartctl(args.device)

    with open(temp_snapshot_file, 'w', encoding='utf-8') as f:
        f.write(current_snapshot_text)

    if not state_file.exists():
        print("No previous state found. Saving current SMART state as baseline.")
        shutil.move(temp_snapshot_file, state_file)
        sys.exit(0)

    print("Analyzing SMART snapshots...")
    options = AnalysisOptions(
        rated_pe_cycles=args.rated_pe_cycles,
        host_lba_size_kb=args.host_lba_size,
        flash_lba_size_kb=args.flash_lba_size,
        capacity_gb=args.capacity,
        output_format=args.format,
    )
    try:
        result = analyze_snapshot_files(
            str(state_file),
            str(temp_snapshot_file),
            options,
        )
    except (ValueError, FileNotFoundError) as e:
        print(f"Error parsing/validating snapshots: {e}", file=sys.stderr)
        temp_snapshot_file.unlink(missing_ok=True)
        sys.exit(1)

    print(f"Drive capacity: {result.capacity_gb:.2f} GB")

    timestamp_str = (
        result.snapshot2.timestamp or datetime.datetime.now()
    ).strftime('%Y%m%d_%H%M%S')
    ext = 'json' if args.format == 'json' else 'txt'
    report_file = args.log_dir / f"report-{timestamp_str}.{ext}"

    with open(report_file, 'w', encoding='utf-8') as f:
        f.write(result.report)
    print(f"Report saved to: {report_file}")

    print("Rotating reports...")
    rotate_reports(args.log_dir, keep_count=2)

    shutil.move(temp_snapshot_file, state_file)
    print("State updated. Daemon run complete.")


if __name__ == '__main__':
    main()
