# SSD Endurance Analyzer

[![Tests](https://github.com/awsation/ssd_endurance_analyzer/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/awsation/ssd_endurance_analyzer/actions/workflows/tests.yml)

[![Pylint](https://github.com/awsation/ssd_endurance_analyzer/actions/workflows/pylint.yml/badge.svg?branch=main)](https://github.com/awsation/ssd_endurance_analyzer/actions/workflows/pylint.yml)

A Python CLI tool that analyzes SSD endurance and estimates lifetime using S.M.A.R.T data from `smartctl` output.

## Features

- 📊 **Comprehensive Metrics**: Calculates WAF, TBW, DWPD, and life expectancy
- 🔍 **Dual Snapshot Analysis**: Compares two smartctl snapshots to track wear over time
- 📈 **P/E Cycle Tracking**: Factors in program/erase cycle wear
- 📋 **ASCII Table Output**: Organized, easy-to-read results
- 🔧 **Flexible Parameters**: Configurable LBA sizes and P/E ratings
- 🖥️ **Multi-Format Support**: Works with both NVMe and SATA drives

## Installation

No Python package dependencies are required; the package uses the Python 3.9+ standard library.
The `smartctl` executable is required at runtime and must be installed separately.

```bash
# Clone the repository and install the package + CLI entry points
cd ssd_endurance_analyzer
pip install -e .
```

## Usage

### Basic Usage

```bash
ssd-analyzer \
  --snapshot1 samples/smartctl_day1.txt \
  --snapshot2 samples/smartctl_day30.txt \
  --rated-pe-cycles 3000
```

Add `--format json` for machine-readable JSON output.

### Capturing smartctl Output

To create snapshot files:

```bash
# First snapshot (JSON recommended, plain text also supported)
sudo smartctl -j -a /dev/nvme0 > smartctl_$(date +%Y%m%d).json

# Wait some time (days/weeks), then capture second snapshot
sudo smartctl -j -a /dev/nvme0 > smartctl_$(date +%Y%m%d).json
```

### Parameters Explained

#### Required Parameters

- `--snapshot1`: First smartctl output file (earlier timestamp)
- `--snapshot2`: Second smartctl output file (later timestamp)
- `--rated-pe-cycles`: Manufacturer rated P/E cycles
  - TLC NAND: typically 3000
  - MLC NAND: typically 10000
  - SLC NAND: typically 100000

#### Optional Parameters

- `--host-lba-size`: Host LBA size in SI KB per data unit count (defaults to `512.0` for NVMe = 512,000 B, `0.512` for SATA = 512 B)
- `--flash-lba-size`: Flash LBA size in SI KB per write unit count (auto-detected for `1GiB`/`32MiB` vendor attributes, otherwise defaults to `512.0` for NVMe, `32.0` for SATA)
- `--capacity`: Drive capacity in SI GB (auto-detected from smartctl if not specified)
- `--output`: Save report to file instead of printing to stdout
- `--format`: Output format (`text` or `json`, default: `text`)

### Example Output

The following is illustrative output; values shown do not represent a measurement or validation of a specific Samsung 970 EVO Plus 500 GB drive.

```
================================================================================
                      SSD ENDURANCE ANALYSIS REPORT
================================================================================

DRIVE INFORMATION
--------------------------------------------------------------------------------
Model                    : Samsung SSD 970 EVO Plus 500GB
Serial Number            : S4EWNF0M123456X
Capacity                 : 500 GB
Drive Type               : NVMe

ANALYSIS PARAMETERS
--------------------------------------------------------------------------------
Host LBA Size            : 0.5 KB per count
Flash LBA Size           : 32 KB per count
Rated P/E Cycles         : 3000
Drive Capacity           : 512 GB

SNAPSHOT COMPARISON
--------------------------------------------------------------------------------
+--------------------+-----------------------+-----------------------+-------------+
| Metric             | Snapshot 1            | Snapshot 2            | Delta       |
+--------------------+-----------------------+-----------------------+-------------+
| Timestamp          | 2026-01-01 10:00:00   | 2026-01-30 10:00:00   | 29.00 days  |
| Data Units Written | 50,000,000            | 52,500,000            | 2,500,000   |
| Power On Hours     | 1,200                 | 1,896                 | 696         |
+--------------------+-----------------------+-----------------------+-------------+

CALCULATED ENDURANCE METRICS
--------------------------------------------------------------------------------
+-------------------+----------------------+------------------------------------+
| Metric            | Value                | Description                        |
+-------------------+----------------------+------------------------------------+
| WAF               | 1.50                 | Write Amplification Factor         |
| TBW (Host)        | 25.00 TB             | Total Bytes Written (Host)         |
| TBW (Flash)       | 37.50 TB             | Total Bytes Written (Flash)        |
| DWPD              | 0.0845               | Drive Writes Per Day               |
| Daily Write Rate  | 43.10 GB/day         | Average daily host writes          |
+-------------------+----------------------+------------------------------------+

WEAR AND LIFETIME ANALYSIS
--------------------------------------------------------------------------------
+---------------------+-----------------------+----------------+
| Metric              | Value                 | Status         |
+---------------------+-----------------------+----------------+
| P/E Cycles Consumed | 146.48                | of 3000        |
| Wear Percentage     | 4.88%                 | Good           |
| Estimated Remaining | 13191 days            | ~36.12 years   |
| Overall Health      |                       | Excellent      |
+---------------------+-----------------------+----------------+
```

## Running as a Background Daemon

The SSD Endurance Analyzer includes a background daemon service designed to run automatically via systemd. It captures weekly snapshots, calculates wear, and maintains the last two reports.

### Installation Instructions

1. **Install the Package**
   Install the package so the `ssd-analyzer-daemon` entry point is available:
   ```bash
   pip install .
   ```
   For an editable development installation, use `pip install -e .` instead.

2. **Configure the Service File**
   Modify `systemd/ssd-endurance-analyzer.service` to match your system:
   - Replace `/dev/nvme0n1` with the actual block device.
   - Replace `3000` with the manufacturer's rated P/E cycle count for your SSD.
   - Add `--host-lba-size` and `--flash-lba-size` only when you need to override detected values.

3. **Install the Systemd Unit Files**
   Copy the service and timer files to the systemd directory:
   ```bash
   sudo cp systemd/ssd-endurance-analyzer.service /etc/systemd/system/
   sudo cp systemd/ssd-endurance-analyzer.timer /etc/systemd/system/
   ```

4. **Reload and Enable**
   Reload systemd and enable the timer:
   ```bash
   sudo systemctl daemon-reload
   sudo systemctl enable --now ssd-endurance-analyzer.timer
   ```

*Logs are stored in `/var/log/ssd-analyzer/` and the state file is kept in `/var/lib/ssd-analyzer/`.*

## Metrics Explained

### WAF (Write Amplification Factor)
Ratio of actual NAND writes to host writes. Higher values indicate more internal drive operations (garbage collection, wear leveling).

### TBW (Total Bytes Written)
Cumulative data written to the drive. Tracked separately for host and flash.

### DWPD (Drive Writes Per Day)
How many times the entire drive capacity is written per day on average.

### P/E Cycles
Program/Erase cycles - the number of times flash cells have been written and erased.

### Life Expectancy
Estimated remaining lifetime based on the write rate observed between the two snapshots and the remaining rated P/E budget.

This estimate is a model extrapolation, not a guarantee. Workload, temperature, controller behavior,
over-provisioning, and NAND write amplification can change actual remaining life.

### Assumptions and Limitations

- When NAND or flash-write counters are unavailable, the analyzer uses WAF `1.0` rather than a measured
  write-amplification factor.
- When no write activity is observed in the snapshot interval, the lifetime result cannot be projected from
  that interval.
- The lifetime estimate assumes the observed daily write rate and WAF remain constant.
- The manufacturer-rated P/E cycle count is drive-specific and must be supplied accurately.

## Determining LBA Sizes

### For NVMe Drives

Check your SSD datasheet or smartctl output. Common values:
- Host LBA: 0.5 KB (512 bytes) or 1 KB (1024 bytes)
- Flash LBA: 16-64 KB depending on NAND architecture

### For SATA Drives

Most SATA drives use:
- Host LBA: 0.512 KB (512 bytes)
- Flash LBA: Varies by controller (check manufacturer specs)

## Troubleshooting

### "Could not parse data units written"
- Ensure smartctl output is complete (`smartctl -a /dev/devicename`)
- Check that the drive supports SMART monitoring
- Verify the output contains "Data Units Written" (NVMe) or LBA write statistics (SATA)

### "Snapshots are from different drives"
- Verify both snapshots are from the same physical drive
- Check serial numbers match

### "Snapshot 1 must be earlier than snapshot 2"
- Ensure files are specified in chronological order
- Check timestamps in smartctl output

## Development

### Running Unit Tests

The project uses [pytest](https://docs.pytest.org/) for testing. Install it into the virtual environment if not already present:

```bash
.venv/bin/pip install pytest
```

Run all tests:

```bash
.venv/bin/python -m pytest -v
```

Run a specific test file:

```bash
.venv/bin/python -m pytest test_smart_parser.py -v
```

### Code Coverage

Install the coverage plugin:

```bash
.venv/bin/pip install pytest-cov
```

Generate a coverage report:

```bash
.venv/bin/python -m pytest --cov=. --cov-report=term-missing
```

To produce an HTML coverage report:

```bash
.venv/bin/python -m pytest --cov=. --cov-report=html
open htmlcov/index.html
```

### Linting

```bash
.venv/bin/pip install pylint
.venv/bin/python -m pylint smart_parser.py endurance_calculator.py formatters.py ssd_analyzer.py
```

## License

MIT License - feel free to use and modify as needed.

## Contributing

Contributions welcome! Please feel free to submit issues or pull requests.
