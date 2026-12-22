#!/usr/bin/env python3
"""
SSD Endurance Analyzer

A CLI tool for analyzing SSD endurance and estimating lifetime based on
S.M.A.R.T data from smartctl output files.
"""

import argparse
import sys
from pathlib import Path

from ssd_endurance_analyzer.analyzer_core import (
    AnalysisOptions,
    analyze_snapshot_files,
    resolve_capacity,
)


def parse_arguments():
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description=(
            'Analyze SSD endurance and estimate lifetime '
            'from smartctl data'
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""\
Example usage:
  %(prog)s \\
    --snapshot1 smartctl_day1.txt \\
    --snapshot2 smartctl_day30.txt \\
    --host-lba-size 0.5 \\
    --flash-lba-size 32 \\
    --rated-pe-cycles 3000 \\
    --capacity 512

Notes:
  - Host LBA size: KB per data unit count from SMART (e.g., 0.5 KB)
  - Flash LBA size: KB per flash write count from SMART (e.g., 32 KB)
  - Capacity: Drive capacity in GB
  - If capacity is not specified, it will be auto-detected from \
smartctl output
        """
    )

    # Required arguments
    parser.add_argument(
        '--snapshot1',
        required=True,
        type=Path,
        help='Path to first smartctl output file (earlier timestamp)'
    )

    parser.add_argument(
        '--snapshot2',
        required=True,
        type=Path,
        help='Path to second smartctl output file (later timestamp)'
    )

    parser.add_argument(
        '--rated-pe-cycles',
        required=True,
        type=int,
        help=(
            'Manufacturer rated P/E cycles '
            '(e.g., 3000 for TLC, 100000 for SLC)'
        )
    )

    # Optional arguments
    parser.add_argument(
        '--host-lba-size',
        type=float,
        help=(
            'Host LBA size in KB per data unit count '
            '(default: 512.0 for NVMe, 0.512 for SATA)'
        )
    )

    parser.add_argument(
        '--flash-lba-size',
        type=float,
        help=(
            'Flash LBA size in KB per write unit count '
            '(default: 512.0 for NVMe, 32.0 for SATA)'
        )
    )

    parser.add_argument(
        '--capacity',
        type=float,
        help='Drive capacity in GB (auto-detected if not specified)'
    )

    parser.add_argument(
        '--output',
        type=Path,
        help='Output file path (prints to stdout if not specified)'
    )

    parser.add_argument(
        '--format',
        choices=['text', 'json'],
        default='text',
        help='Report output format (default: text)'
    )

    return parser.parse_args()


def _determine_capacity(args, snapshot2):
    """Determine drive capacity in SI GB from args or auto-detect."""
    try:
        return resolve_capacity(args.capacity, snapshot2)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)


def main():
    """Main entry point."""
    args = parse_arguments()

    try:
        print("Analyzing smartctl snapshots...", file=sys.stderr)
        options = AnalysisOptions(
            rated_pe_cycles=args.rated_pe_cycles,
            host_lba_size_kb=args.host_lba_size,
            flash_lba_size_kb=args.flash_lba_size,
            capacity_gb=args.capacity,
            output_format=args.format,
        )
        result = analyze_snapshot_files(
            str(args.snapshot1),
            str(args.snapshot2),
            options,
        )
        print(
            f"Drive capacity: {result.capacity_gb:.2f} GB",
            file=sys.stderr
        )

        # Output report
        if args.output:
            with open(args.output, 'w', encoding='utf-8') as f:
                f.write(result.report)
            print(
                f"\nReport saved to: {args.output}",
                file=sys.stderr
            )
        else:
            if args.format == 'json':
                print(result.report)
            else:
                print("\n" + result.report)

        print("\nAnalysis complete!", file=sys.stderr)

    except FileNotFoundError as exc:
        print(f"Error: File not found - {exc}", file=sys.stderr)
        sys.exit(1)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    main()
