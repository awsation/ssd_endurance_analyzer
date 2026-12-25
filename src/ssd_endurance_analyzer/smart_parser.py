#!/usr/bin/env python3
"""
SMART Data Parser Module

Parses smartctl output files and extracts relevant SSD health metrics.
Supports both NVMe and SATA drive formats.
"""

import json
import re
from datetime import datetime
from typing import Optional
from dataclasses import dataclass, field

GIB_IN_SI_KB = (1024 ** 3) / 1000.0
MIB32_IN_SI_KB = (32 * (1024 ** 2)) / 1000.0


@dataclass
class SmartData:  # pylint: disable=too-many-instance-attributes
    """Container for parsed SMART data from a single snapshot."""

    timestamp: Optional[datetime] = None
    model: Optional[str] = None
    serial: Optional[str] = None
    capacity_bytes: Optional[int] = None
    data_units_written: Optional[int] = None  # Raw counter value
    data_units_read: Optional[int] = None     # Raw counter value
    nand_writes: Optional[int] = None         # Raw NAND/flash write counter
    nand_writes_lba_size_kb: Optional[float] = None
    power_on_hours: Optional[int] = None
    percentage_used: Optional[int] = None
    available_spare: Optional[int] = None
    is_nvme: bool = field(default=False)

    def __repr__(self):
        return (f"SmartData(model={self.model}, serial={self.serial}, "
                f"timestamp={self.timestamp}, "
                f"data_units_written={self.data_units_written})")


class SmartParser:
    """Parser for smartctl output files."""

    @staticmethod
    def parse_file(filepath: str) -> SmartData:
        """
        Parse a smartctl output file (JSON or text) and extract metrics.

        Args:
            filepath: Path to the smartctl output file

        Returns:
            SmartData object containing parsed metrics

        Raises:
            FileNotFoundError: If the file doesn't exist
            ValueError: If critical data cannot be parsed
        """
        with open(filepath, 'r', encoding='utf-8') as f:
            content = f.read()

        return SmartParser.parse_text(content, source=filepath)

    @staticmethod
    def parse_text(content: str, source: str = "<string>") -> SmartData:
        """
        Parse smartctl output string (JSON from -j or plain text).

        Args:
            content: Raw smartctl output
            source: Label used in error messages

        Returns:
            SmartData object containing parsed metrics

        Raises:
            ValueError: If critical data cannot be parsed
        """
        data = SmartData()

        if content.lstrip().startswith('{'):
            try:
                payload = json.loads(content)
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"Invalid smartctl JSON in {source}: {exc}"
                ) from exc
            _parse_json(payload, data)
        else:
            _parse_text_content(content, data)

        # Validate essential data
        if data.data_units_written is None:
            raise ValueError(
                f"Could not parse data units written from {source}")

        return data

    @staticmethod
    def validate_snapshots(snapshot1: SmartData,
                           snapshot2: SmartData) -> None:
        """
        Validate that two snapshots are from the same drive
        and in correct order.

        Args:
            snapshot1: First snapshot
            snapshot2: Second snapshot

        Raises:
            ValueError: If snapshots are invalid or incompatible
        """
        # Check same drive
        if snapshot1.serial and snapshot2.serial:
            if snapshot1.serial != snapshot2.serial:
                raise ValueError(
                    f"Snapshots are from different drives: "
                    f"{snapshot1.serial} vs {snapshot2.serial}")

        # Check timestamp order
        if snapshot1.timestamp is None or snapshot2.timestamp is None:
            raise ValueError(
                "Both snapshots must have valid timestamps"
            )
        if snapshot1.timestamp >= snapshot2.timestamp:
            raise ValueError(
                "Snapshot 1 must be earlier than snapshot 2")

        # Check data units written - should be monotonically increasing
        if snapshot2.data_units_written < snapshot1.data_units_written:
            raise ValueError(
                "Data units written decreased between snapshots - "
                "check snapshot order")


def _parse_text_content(content: str, data: SmartData) -> None:
    """Parse plain-text smartctl output into SmartData."""
    data.is_nvme = 'NVMe' in content or 'NVME' in content

    _parse_timestamp(content, data)

    model_match = re.search(
        r'(?:Device Model|Model Number|Product):\s+(.+)', content)
    if model_match:
        data.model = model_match.group(1).strip()

    serial_match = re.search(r'Serial Number:\s+(.+)', content)
    if serial_match:
        data.serial = serial_match.group(1).strip()

    _parse_capacity(content, data)

    if data.is_nvme:
        _parse_nvme_fields(content, data)
    else:
        _parse_sata_fields(content, data)


def _parse_json(payload: dict, data: SmartData) -> None:
    """Parse smartctl -j JSON output into SmartData."""
    protocol = str(payload.get('device', {}).get('protocol', '')).upper()
    data.is_nvme = (
        protocol == 'NVME'
        or 'nvme_smart_health_information_log' in payload
    )

    local_time = payload.get('local_time', {})
    if isinstance(local_time.get('time_t'), (int, float)):
        data.timestamp = datetime.fromtimestamp(local_time['time_t'])

    data.model = payload.get('model_name')
    data.serial = payload.get('serial_number')

    cap_bytes = payload.get('user_capacity', {}).get('bytes')
    if cap_bytes is None:
        namespaces = payload.get('nvme_namespaces') or []
        if namespaces and isinstance(namespaces[0], dict):
            cap_bytes = namespaces[0].get('size', {}).get('bytes')
    if cap_bytes is not None:
        data.capacity_bytes = int(cap_bytes)

    if data.is_nvme:
        _parse_json_nvme(payload, data)
    else:
        _parse_json_sata(payload, data)


def _parse_json_nvme(payload: dict, data: SmartData) -> None:
    """Extract NVMe SMART fields from smartctl -j payload."""
    log = payload.get('nvme_smart_health_information_log', {})
    if 'data_units_written' in log:
        data.data_units_written = int(log['data_units_written'])
    if 'data_units_read' in log:
        data.data_units_read = int(log['data_units_read'])
    if 'power_on_hours' in log:
        data.power_on_hours = int(log['power_on_hours'])
    if 'percentage_used' in log:
        data.percentage_used = int(log['percentage_used'])
    if 'available_spare' in log:
        data.available_spare = int(log['available_spare'])

    for key in ('nand_writes', 'physical_media_units_written'):
        if key in log:
            data.nand_writes = int(log[key])
            break


def _parse_json_sata(payload: dict, data: SmartData) -> None:
    """Extract SATA SMART fields from smartctl -j payload."""
    table = payload.get('ata_smart_attributes', {}).get('table', [])
    for attr in table:
        attr_id = attr.get('id')
        name = str(attr.get('name', ''))
        raw_val = attr.get('raw', {}).get('value')
        if raw_val is None:
            continue

        if attr_id == 241 or name == 'Total_LBAs_Written':
            data.data_units_written = int(raw_val)
        elif attr_id == 9 or name == 'Power_On_Hours':
            data.power_on_hours = int(raw_val)
        elif _is_nand_write_attr(attr_id, name):
            data.nand_writes = int(raw_val)
            data.nand_writes_lba_size_kb = _infer_nand_unit_kb(attr_id, name)

    if data.power_on_hours is None:
        poh = payload.get('power_on_time', {}).get('hours')
        if poh is not None:
            data.power_on_hours = int(poh)


def _is_nand_write_attr(attr_id: Optional[int], name: str) -> bool:
    """Return True if a SATA SMART attribute represents NAND/flash writes."""
    lower = name.lower()
    if 'nand_write' in lower or 'flash_write' in lower:
        return True
    return attr_id == 249


def _infer_nand_unit_kb(
    attr_id: Optional[int], name: str
) -> Optional[float]:
    """Infer SI KB per count for known SATA NAND write attributes."""
    lower = name.lower()
    if '32mib' in lower or '32mb' in lower:
        return MIB32_IN_SI_KB
    if '1gib' in lower or 'gib' in lower or attr_id == 249:
        return GIB_IN_SI_KB
    return None


def _parse_timestamp(content: str, data: SmartData) -> None:
    """Parse timestamp from smartctl local time line."""
    timestamp_match = re.search(
        r'Local Time is:\s+(.+?)(?:\n|$)', content)
    if timestamp_match:
        time_str = timestamp_match.group(1).strip()
        # Remove timezone for fallback, as strptime may reject
        # non-local timezones (like EST on UTC CI)
        time_str_no_tz = re.sub(r'\s+[A-Z]{3,5}$', '', time_str).strip()

        for ts_str in [time_str, time_str_no_tz]:
            for fmt in ['%a %b %d %H:%M:%S %Y %Z',
                         '%a %b %d %H:%M:%S %Y',
                         '%Y-%m-%d %H:%M:%S',
                         '%c']:
                try:
                    data.timestamp = datetime.strptime(ts_str, fmt)
                    break
                except ValueError:
                    continue
            if data.timestamp is not None:
                break


def _parse_capacity(content: str, data: SmartData) -> None:
    """Parse drive capacity from smartctl output."""
    capacity_match = re.search(
        r'User Capacity:\s+([0-9,]+)\s+bytes', content)
    if capacity_match:
        data.capacity_bytes = int(
            capacity_match.group(1).replace(',', ''))
    else:
        # Try alternate format for NVMe
        capacity_match = re.search(
            r'Namespace 1 Size/Capacity:\s+([0-9,]+)\s+', content)
        if capacity_match:
            data.capacity_bytes = int(
                capacity_match.group(1).replace(',', ''))


def _parse_nvme_fields(content: str, data: SmartData) -> None:
    """Parse NVMe-specific SMART fields."""
    written_match = re.search(
        r'Data Units Written:\s+([0-9,]+)', content)
    if written_match:
        data.data_units_written = int(
            written_match.group(1).replace(',', ''))

    read_match = re.search(
        r'Data Units Read:\s+([0-9,]+)', content)
    if read_match:
        data.data_units_read = int(
            read_match.group(1).replace(',', ''))

    power_on_match = re.search(
        r'Power On Hours:\s+([0-9,]+)', content)
    if power_on_match:
        data.power_on_hours = int(
            power_on_match.group(1).replace(',', ''))

    pct_used_match = re.search(
        r'Percentage Used:\s+([0-9]+)%', content)
    if pct_used_match:
        data.percentage_used = int(pct_used_match.group(1))

    spare_match = re.search(
        r'Available Spare:\s+([0-9]+)%', content)
    if spare_match:
        data.available_spare = int(spare_match.group(1))

    nand_match = re.search(
        r'(?:NAND\s+Writes|Physical\s+Media\s+Units\s+Written)'
        r'(?:\s*\([^)]+\))?:\s+([0-9,]+)',
        content,
        re.IGNORECASE,
    )
    if nand_match:
        data.nand_writes = int(nand_match.group(1).replace(',', ''))


def _parse_sata_fields(content: str, data: SmartData) -> None:
    """Parse SATA-specific SMART fields."""
    lba_pattern = (
        r'(?:241|Total_LBAs_Written)'
        r'\s+\S+\s+\S+\s+\S+\s+\S+\s+\S+\s+\S+\s+\S+\s+\S+\s+(\d+)'
    )
    lba_written_match = re.search(lba_pattern, content)
    if lba_written_match:
        data.data_units_written = int(lba_written_match.group(1))

    poh_pattern = (
        r'(?:9|Power_On_Hours)'
        r'\s+\S+\s+\S+\s+\S+\s+\S+\s+\S+\s+\S+\s+\S+\s+\S+\s+(\d+)'
    )
    power_on_match = re.search(poh_pattern, content)
    if power_on_match:
        data.power_on_hours = int(power_on_match.group(1))

    for line in content.splitlines():
        fields = line.split()
        if len(fields) < 2:
            continue
        try:
            attr_id = int(fields[0])
        except ValueError:
            continue

        attr_name = fields[1]
        if not _is_nand_write_attr(attr_id, attr_name):
            continue

        raw_value = fields[-1].replace(',', '')
        if raw_value.isdigit():
            data.nand_writes = int(raw_value)
            data.nand_writes_lba_size_kb = _infer_nand_unit_kb(
                attr_id, attr_name)
