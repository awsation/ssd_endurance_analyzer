#!/usr/bin/env python3
"""
Shared Analysis Pipeline

Provides common snapshot parsing, parameter resolution, endurance calculation,
and report rendering used by both the CLI and daemon entry points.
"""

from dataclasses import dataclass
from typing import Optional, Tuple

from ssd_endurance_analyzer.smart_parser import SmartData, SmartParser
from ssd_endurance_analyzer.endurance_calculator import (
    BYTES_PER_GB,
    NVME_HOST_LBA_SIZE_KB,
    SATA_HOST_LBA_SIZE_KB,
    EnduranceCalculator,
    EnduranceMetrics,
)
from ssd_endurance_analyzer.formatters import (
    format_analysis_report,
    format_json_report,
)


@dataclass
class AnalysisOptions:
    """Configuration options for an endurance analysis run."""

    rated_pe_cycles: int
    host_lba_size_kb: Optional[float] = None
    flash_lba_size_kb: Optional[float] = None
    capacity_gb: Optional[float] = None
    output_format: str = "text"


@dataclass
class AnalysisResult:
    """Output of a completed endurance analysis."""

    snapshot1: SmartData
    snapshot2: SmartData
    metrics: EnduranceMetrics
    capacity_gb: float
    host_lba_size_kb: float
    flash_lba_size_kb: float
    report: str


def resolve_capacity(
    requested_capacity_gb: Optional[float],
    snapshot: SmartData,
) -> float:
    """Resolve drive capacity in SI GB from explicit value or snapshot."""
    if requested_capacity_gb:
        return requested_capacity_gb
    if snapshot.capacity_bytes:
        return snapshot.capacity_bytes / BYTES_PER_GB
    raise ValueError(
        "Could not auto-detect capacity. Please specify --capacity"
    )


def resolve_lba_sizes(
    host_lba_size_kb: Optional[float],
    flash_lba_size_kb: Optional[float],
    snapshot: SmartData,
) -> Tuple[float, float]:
    """Resolve host and flash LBA sizes in SI KB."""
    host_lba = host_lba_size_kb
    if host_lba is None:
        host_lba = (
            NVME_HOST_LBA_SIZE_KB if snapshot.is_nvme
            else SATA_HOST_LBA_SIZE_KB
        )

    flash_lba = flash_lba_size_kb
    if flash_lba is None:
        if isinstance(snapshot.nand_writes_lba_size_kb, (int, float)):
            flash_lba = float(snapshot.nand_writes_lba_size_kb)
        else:
            flash_lba = NVME_HOST_LBA_SIZE_KB if snapshot.is_nvme else 32.0

    return host_lba, flash_lba


def render_report(  # pylint: disable=too-many-arguments,too-many-positional-arguments
    result_format: str,
    snapshot1: SmartData,
    snapshot2: SmartData,
    metrics: EnduranceMetrics,
    options: AnalysisOptions,
    capacity_gb: float,
    host_lba_kb: float,
    flash_lba_kb: float,
) -> str:
    """Render the endurance report in the requested format ('text' or 'json')."""
    if result_format == "json":
        return format_json_report(
            snapshot1=snapshot1,
            snapshot2=snapshot2,
            metrics=metrics,
            host_lba_size_kb=host_lba_kb,
            flash_lba_size_kb=flash_lba_kb,
            rated_pe_cycles=options.rated_pe_cycles,
            capacity_gb=capacity_gb,
        )
    if result_format == "text":
        return format_analysis_report(
            snapshot1=snapshot1,
            snapshot2=snapshot2,
            metrics=metrics,
            host_lba_size_kb=host_lba_kb,
            flash_lba_size_kb=flash_lba_kb,
            rated_pe_cycles=options.rated_pe_cycles,
            capacity_gb=capacity_gb,
        )
    raise ValueError(f"Unsupported output format: {result_format}")


def analyze_snapshot_files(
    snapshot1_path: str,
    snapshot2_path: str,
    options: AnalysisOptions,
) -> AnalysisResult:
    """Parse two snapshot files, calculate metrics, and render the report."""
    parser = SmartParser()
    snapshot1 = parser.parse_file(snapshot1_path)
    snapshot2 = parser.parse_file(snapshot2_path)
    parser.validate_snapshots(snapshot1, snapshot2)

    capacity_gb = resolve_capacity(options.capacity_gb, snapshot2)
    host_lba_kb, flash_lba_kb = resolve_lba_sizes(
        options.host_lba_size_kb,
        options.flash_lba_size_kb,
        snapshot2,
    )

    calculator = EnduranceCalculator(
        host_lba_size_kb=host_lba_kb,
        flash_lba_size_kb=flash_lba_kb,
        rated_pe_cycles=options.rated_pe_cycles,
        capacity_gb=capacity_gb,
    )
    metrics = calculator.calculate(
        snapshot1_data_units_written=snapshot1.data_units_written,
        snapshot2_data_units_written=snapshot2.data_units_written,
        snapshot1_timestamp=snapshot1.timestamp,
        snapshot2_timestamp=snapshot2.timestamp,
        snapshot1_nand_writes=snapshot1.nand_writes,
        snapshot2_nand_writes=snapshot2.nand_writes,
    )
    report = render_report(
        result_format=options.output_format,
        snapshot1=snapshot1,
        snapshot2=snapshot2,
        metrics=metrics,
        options=options,
        capacity_gb=capacity_gb,
        host_lba_kb=host_lba_kb,
        flash_lba_kb=flash_lba_kb,
    )
    return AnalysisResult(
        snapshot1=snapshot1,
        snapshot2=snapshot2,
        metrics=metrics,
        capacity_gb=capacity_gb,
        host_lba_size_kb=host_lba_kb,
        flash_lba_size_kb=flash_lba_kb,
        report=report,
    )
