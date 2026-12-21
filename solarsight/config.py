"""Central configuration and paths for SolarSight."""

from __future__ import annotations

from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
EXPORTS_DIR = DATA_DIR / "exports"
DOCS_DIR = ROOT_DIR / "docs"
POWERBI_DIR = ROOT_DIR / "powerbi"
SQL_DIR = ROOT_DIR / "sql"
DUCKDB_PATH = PROCESSED_DIR / "solarsight.duckdb"
INGESTION_LOG_PATH = RAW_DIR / "ingestion_log.json"

# Public OEDI S3 sources (accessed anonymously via aws s3 --no-sign-request)
PVDAQ_S3_BASE = "s3://oedi-data-lake/pvdaq/2023-solar-data-prize"

# Core lightweight files to ingest for MVP system 2107 (~37 MiB total across all years)
SYSTEM_2107_FILES = [
    "metadata/2107_system_metadata.json",
    "data/2107_meter_15m_data.csv",
    "data/2107_meter_15m_data_2024.csv",
    "data/2107_meter_15m_data_2025.csv",
    "data/2107_irradiance_data.csv",
    "data/2107_irradiance_data_2024.csv",
    "data/2107_irradiance_15m_data_2025.csv",
    "data/2107_environment_data.csv",
    "data/2107_environment_data_2024.csv",
    "data/2107_environment_15m_data_2025.csv",
]

# Already-downloaded sample files for cross-asset / sensor-drift validation (System 9068)
SYSTEM_9068_SAMPLE_FILES = [
    "metadata/9068_system_metadata.json",
    "data/9068_ac_power_data_20240101_20250430.csv",
    "data/9068_irradiance_data_20240101_20250430.csv",
    "data/9068_meter_data_20240101_20250430.csv",
]

# Canonical unit targets
CANONICAL_UNITS = {
    "ac_power": "kW",
    "poa_irradiance": "W/m2",
    "ambient_temperature": "C",
    "wind_speed": "m/s",
    "wind_direction": "deg",
}

# Physical plausibility bounds (in canonical units)
PLAUSIBILITY_BOUNDS = {
    "poa_irradiance": (0.0, 1450.0),       # W/m2
    "ambient_temperature": (-40.0, 55.0),  # C
    "wind_speed": (0.0, 50.0),             # m/s
    "wind_direction": (0.0, 360.0),        # deg
}
