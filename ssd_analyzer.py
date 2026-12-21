#!/usr/bin/env python3
"""
SSD Endurance Analyzer

A CLI tool for analyzing SSD endurance and estimating lifetime based on
S.M.A.R.T data from smartctl output files.
"""

import argparse
import sys
from pathlib import Path

from smart_parser import SmartParser
from endurance_calculator import (
    EnduranceCalculator,
    BYTES_PER_GB,
    NVME_HOST_LBA_SIZE_KB,
    SATA_HOST_LBA_SIZE_KB,
)
from formatters import format_analysis_report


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

    return parser.parse_args()


def _determine_capacity(args, snapshot2):
    """Determine drive capacity in SI GB from args or auto-detect."""
    if args.capacity:
        return args.capacity
    if snapshot2.capacity_bytes:
        return snapshot2.capacity_bytes / BYTES_PER_GB

    print(
        "Error: Could not auto-detect capacity. "
        "Please specify --capacity",
        file=sys.stderr
    )
    sys.exit(1)


def _determine_lba_sizes(args, snapshot2):
    """Resolve host and flash LBA sizes in SI KB."""
    host_lba = args.host_lba_size
    if host_lba is None:
        host_lba = (
            NVME_HOST_LBA_SIZE_KB if snapshot2.is_nvme
            else SATA_HOST_LBA_SIZE_KB
        )
    flash_lba = args.flash_lba_size
    if flash_lba is None:
        if isinstance(snapshot2.nand_writes_lba_size_kb, (int, float)):
            flash_lba = float(snapshot2.nand_writes_lba_size_kb)
        else:
            flash_lba = NVME_HOST_LBA_SIZE_KB if snapshot2.is_nvme else 32.0
    return host_lba, flash_lba


def main():
    """Main entry point."""
    args = parse_arguments()

    try:
        # Parse smartctl outputs
        print("Parsing smartctl outputs...", file=sys.stderr)
        parser = SmartParser()

        snapshot1 = parser.parse_file(str(args.snapshot1))
        snapshot2 = parser.parse_file(str(args.snapshot2))

        # Validate snapshots
        parser.validate_snapshots(snapshot1, snapshot2)

        # Determine capacity and LBA sizes
        capacity_gb = _determine_capacity(args, snapshot2)
        host_lba_kb, flash_lba_kb = _determine_lba_sizes(args, snapshot2)
        print(
            f"Drive capacity: {capacity_gb:.2f} GB",
            file=sys.stderr
        )

        # Create calculator
        calculator = EnduranceCalculator(
            host_lba_size_kb=host_lba_kb,
            flash_lba_size_kb=flash_lba_kb,
            rated_pe_cycles=args.rated_pe_cycles,
            capacity_gb=capacity_gb
        )

        # Calculate metrics
        print(
            "Calculating endurance metrics...", file=sys.stderr
        )
        metrics = calculator.calculate(
            snapshot1_data_units_written=snapshot1.data_units_written,
            snapshot2_data_units_written=snapshot2.data_units_written,
            snapshot1_timestamp=snapshot1.timestamp,
            snapshot2_timestamp=snapshot2.timestamp,
            snapshot1_nand_writes=snapshot1.nand_writes,
            snapshot2_nand_writes=snapshot2.nand_writes,
        )

        # Generate report
        print("Generating report...", file=sys.stderr)
        report = format_analysis_report(
            snapshot1=snapshot1,
            snapshot2=snapshot2,
            metrics=metrics,
            host_lba_size_kb=host_lba_kb,
            flash_lba_size_kb=flash_lba_kb,
            rated_pe_cycles=args.rated_pe_cycles,
            capacity_gb=capacity_gb
        )

        # Output report
        if args.output:
            with open(args.output, 'w', encoding='utf-8') as f:
                f.write(report)
            print(
                f"\nReport saved to: {args.output}",
                file=sys.stderr
            )
        else:
            print("\n" + report)

        print("\nAnalysis complete!", file=sys.stderr)

    except FileNotFoundError as exc:
        print(f"Error: File not found - {exc}", file=sys.stderr)
        sys.exit(1)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    main()
