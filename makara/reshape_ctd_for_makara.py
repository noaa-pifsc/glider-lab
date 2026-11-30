
"""
reshape_ctd_for_makara.py
============================
Reshape Seaglider CTD data from wide format to the long format required
by the Makara database, producing an importable sensor_values.csv.

Extended Description
--------------------
Reads a Seaglider CTD CSV file where each row is one timestamp and each
measured variable (temperature, salinity, depth) is a separate column.
Reshapes it so each row represents a single value for a single variable
at a single point in time, matching the structure Makara expects for
sensor_values. Rows with missing (NaN) values are dropped. Output is
sorted by sensor type, then by timestamp within each sensor.

Inputs
------
MISSION_NAME : str
    Seaglider mission string used to call the correct CTD CSV file (produced by
    the Seaglider agate (MATLAB) pipeline and name the output file.
    Expected columns: DateTime_UTC, Depth_m, Temperature_C, Salinity_PSU.
    Datetime format expected: DD-Mon-YYYY HH:MM:SS (e.g. 11-Apr-2023 20:35:34).

Outputs
-------
sensor_values_outputs/sensor_values_<mission>_<YYYYMMDD>.csv : csv
    Dated archive copy of the long-format sensor values, saved to
    OUTPUT_DIR. Contains one row per timestamp and variable, with
    columns: organization_code, deployment_code, sensor_dataset_code,
    sensor_value_datetime, sensor_value_value, sensor_value_rejected,
    sensor_value_comments. Multiple missions can be merged using
    merge_sensor_values.py before importing to Makara.

to_import/sensor_values.csv : csv
    Import-ready copy saved to the to_import/ folder alongside
    sensor_datasets.csv. Overwritten each run. This is the file
    uploaded to Makara.

Dependencies
------------
pandas >= 1.3

Notes
-----
USER SETTINGS at the top of the script must be updated for each new
deployment: MISSION_NAME, ORGANIZATION_CODE, and VARIABLE_MAP should
all be verified before running. DEPLOYMENT_CODE is derived automatically.

Timestamps are output in ISO 8601 UTC format (e.g. 2023-04-11T20:35:34Z).

References
----------
Makara lab manual : https://makara-462670382708.us-east4.run.app/docs/lab-manual/
Glider lab        : https://noaa-pifsc.github.io/glider-lab/

Authors
-------
Selene Fregosi <selene.fregosi@noaa.gov>
With AI coding support from Claude.

Created
-------
2026-11-30
"""

# =============================================================================
# IMPORTS  — standard libraries that do the heavy lifting
# =============================================================================
import pandas as pd   # for reading and reshaping CSV data
import os             # for building file paths
from datetime import datetime

# =============================================================================
# USER SETTINGS  — edit these before each run
# =============================================================================

MISSION_NAME       = "sg679_MHI_May2023"
ORGANIZATION_CODE  = "OSU"
OUTPUT_DIR         = "sensor_values_outputs"

DATETIME_COLUMN    = "DateTime_UTC"
DATETIME_FORMAT    = "%Y-%m-%dT%H:%M:%SZ"

VARIABLE_MAP = {
    "Temperature_C": "TEMP_DATA",
    "Salinity_PSU":  "SALINITY_DATA",
    "Depth_m":       "DEPTH_DATA",
}

# =============================================================================
# DERIVED SETTINGS  — built automatically from USER SETTINGS above
#                     edit only if file naming convention changes
# =============================================================================

DEPLOYMENT_CODE    = ORGANIZATION_CODE.upper() + "_" + MISSION_NAME.upper()

INPUT_CSV = os.path.join("input_ctd_csvs", MISSION_NAME  + "_CTD.csv")

OUTPUT_CSV_ARCHIVE = os.path.join(OUTPUT_DIR, 
                          "sensor_values_" + MISSION_NAME + "_" 
                          + datetime.now().strftime("%Y%m%d") + ".csv")
OUTPUT_CSV_IMPORT = os.path.join("to_import", "sensor_values.csv")

# =============================================================================
# HELPER FUNCTIONS
# =============================================================================

def load_glider_csv(filepath):
    """
    Read the glider CTD CSV into a pandas DataFrame.

    Parameters
    ----------
    filepath : str
        Path to the input CSV file.

    Returns
    -------
    pd.DataFrame
        Raw data as loaded from the file.
    """
    print(f"  Reading: {filepath}")
    df = pd.read_csv(filepath)
    print(f"  → Loaded {len(df):,} rows and {len(df.columns)} columns.")
    print(f"  → Columns found: {list(df.columns)}")
    return df


def parse_datetimes(df, datetime_col):
    """
    Convert the timestamp column to proper datetime objects so we can
    reformat them consistently.

    Parameters
    ----------
    df : pd.DataFrame
        The raw data frame.
    datetime_col : str
        Name of the column that holds timestamps.

    Returns
    -------
    pd.DataFrame
        Same data frame with the datetime column converted.
    """
    print(f"\n  Parsing timestamps from column '{datetime_col}' ...")
    df[datetime_col] = pd.to_datetime(df[datetime_col], format="%d-%b-%Y %H:%M:%S")
    print(f"  → Example timestamp after parsing: {df[datetime_col].iloc[0]}")
    return df


def melt_to_long_format(df, datetime_col, variable_map, org_code, deploy_code, dt_format):
    """
    Reshape the data from wide format (one row per timestamp, many value columns)
    to long format (one row per timestamp + variable combination).

    Wide format example:
        DateTime_UTC | Depth_m | Temperature_C | Salinity_PSU
        -------------|---------|---------------|-------------
        2023-04-11   | 1.0     | 25.1          | NaN

    Long format example (what Makara needs):
        deployment_code        | sensor_dataset_code | sensor_value_datetime | sensor_value_value
        -----------------------|---------------------|-----------------------|-------------------
        OSU_SG639_MHI_APR2023  | DEPTH_DATA          | 2023-04-11T...        | 1.0
        OSU_SG639_MHI_APR2023  | TEMP_DATA           | 2023-04-11T...        | 25.1

    Parameters
    ----------
    df : pd.DataFrame
        The parsed data frame.
    datetime_col : str
        Name of the timestamp column.
    variable_map : dict
        Maps CTD column names → Makara sensor_dataset_code values.
    org_code : str
        Makara organization_code, e.g. "OSU".
    deploy_code : str
        Makara deployment_code, e.g. "OSU_SG639_MHI_APR2023".
    dt_format : str
        strftime format string for the output timestamps.

    Returns
    -------
    pd.DataFrame
        Long-format data ready for Makara, with all required columns.
    """
    # Verify that all requested columns actually exist in the input file
    missing = [col for col in variable_map if col not in df.columns]
    if missing:
        raise ValueError(
            f"These columns from VARIABLE_MAP were not found in the input file: {missing}\n"
            f"Available columns are: {list(df.columns)}"
        )

    print(f"\n  Reshaping {len(variable_map)} variable(s): {list(variable_map.keys())}")

    all_parts = []  # we'll build one chunk per variable, then stack them

    for ctd_col, dataset_code in variable_map.items():
        print(f"    Processing '{ctd_col}' → sensor_dataset_code='{dataset_code}' ...", end=" ")

        # Pull just the two columns we need for this variable
        chunk = df[[datetime_col, ctd_col]].copy()

        # Drop rows where the measurement value is missing (NaN)
        # — Makara does not want blank value rows
        chunk = chunk.dropna(subset=[ctd_col])

        # Build the output columns Makara requires
        chunk["organization_code"]     = org_code
        chunk["deployment_code"]       = deploy_code
        chunk["sensor_dataset_code"]   = dataset_code
        chunk["sensor_value_datetime"] = chunk[datetime_col].dt.strftime(dt_format)
        chunk["sensor_value_value"]    = chunk[ctd_col]
        chunk["sensor_value_rejected"] = ""   # leave blank; flag bad data here if needed
        chunk["sensor_value_comments"] = ""   # leave blank; add notes here if needed

        # Keep only the final output columns in the right order
        chunk = chunk[[
            "organization_code",
            "deployment_code",
            "sensor_dataset_code",
            "sensor_value_datetime",
            "sensor_value_value",
            "sensor_value_rejected",
            "sensor_value_comments",
        ]]

        print(f"{len(chunk):,} rows kept.")
        all_parts.append(chunk)

    # Stack all variable chunks into one tall table
    result = pd.concat(all_parts, ignore_index=True)

    # Sort by variable and then timestamp
    result = result.sort_values(
        ["sensor_dataset_code", "sensor_value_datetime"]
    ).reset_index(drop=True)

    print(f"\n  → Total output rows: {len(result):,}")
    return result


def save_output(df, output_path):
    """
    Write the final long-format data to a CSV file.

    Parameters
    ----------
    df : pd.DataFrame
        The reshaped data.
    output_path : str
        Where to write the CSV.
    """
    # make directory if needed
    os.makedirs(os.path.dirname(output_path), exist_ok=True)

    df.to_csv(output_path, index=False)
    print(f"\n  ✓ Saved: {output_path}")
    print(f"    ({len(df):,} rows × {len(df.columns)} columns)")


# =============================================================================
# MAIN  — this runs when you execute the script
# =============================================================================

def main():
    print("=" * 60)
    print("  Glider CTD → Makara sensor_values reshaper")
    print("=" * 60)

    # Step 1: Resolve input path (handles relative and absolute paths)
    script_dir = os.path.dirname(os.path.abspath(__file__))
    input_path = INPUT_CSV if os.path.isabs(INPUT_CSV) else os.path.join(script_dir, INPUT_CSV)
    output_path_archive = (
        OUTPUT_CSV_ARCHIVE if os.path.isabs(OUTPUT_CSV_ARCHIVE)
        else os.path.join(script_dir, OUTPUT_CSV_ARCHIVE)
    )
    output_path_import = (
        OUTPUT_CSV_IMPORT if os.path.isabs(OUTPUT_CSV_IMPORT)
        else os.path.join(script_dir, OUTPUT_CSV_IMPORT)
    )

    # Step 2: Load the raw glider data
    print("\n[1/4] Loading input data ...")
    df_raw = load_glider_csv(input_path)

    # Step 3: Parse the datetime column into proper datetime objects
    print("\n[2/4] Parsing timestamps ...")
    df_parsed = parse_datetimes(df_raw, DATETIME_COLUMN)

    # Step 4: Reshape from wide to long format
    print("\n[3/4] Reshaping to long format ...")
    df_long = melt_to_long_format(
        df=df_parsed,
        datetime_col=DATETIME_COLUMN,
        variable_map=VARIABLE_MAP,
        org_code=ORGANIZATION_CODE,
        deploy_code=DEPLOYMENT_CODE,
        dt_format=DATETIME_FORMAT,
    )

    # Step 5: Save the result - one with mission/date to archive, one to import
    print("\n[4/4] Saving output ...")
    save_output(df_long, output_path_archive)
    save_output(df_long, output_path_import)

    # Step 6: Print a preview so you can sanity-check the output
    print("\n--- Preview of first 6 rows ---")
    print(df_long.head(6).to_string(index=False))
    print("\n--- Row counts by sensor_dataset_code ---")
    print(df_long["sensor_dataset_code"].value_counts().to_string())

    print(f"\n✓ Done reshaping {MISSION_NAME}.")
    print("=" * 60)


# This guard ensures main() only runs when you execute the script directly,
# not when another script imports it as a module.
if __name__ == "__main__":
    main()
