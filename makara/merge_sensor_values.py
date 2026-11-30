"""
merge_sensor_values.py
=======================
Merge any number of sensor_values CSV files into a single validated
sensor_values.csv for upload to the Makara database.

Extended Description
--------------------
Reads all sensor_values CSV files built from the missions listed in
MISSIONS, stacks them into one table, then validates every row against
sensor_datasets.csv. Any row whose (deployment_code, sensor_dataset_code)
pair is not present in sensor_datasets.csv is flagged, reported, and
removed before saving. Intended to be run after reshape_ctd_for_makara.py
has been run for each mission.

A summary of row counts by deployment and sensor type is printed so you
can verify the output before uploading.

Inputs
------
MISSIONS : list of str
    One or more Seaglider mission strings matching those used in
    reshape_ctd_for_makara.py, e.g. "sg639_MHI_Apr2023". Used to build
    the expected sensor_values filenames automatically.

SENSOR_DATASETS_CSV : str
    The sensor_datasets.csv reference file exported from Makara.
    Must contain at minimum: deployment_code, sensor_dataset_code.

Outputs
-------
Outputs
-------
to_import/sensor_values.csv : csv
    Merged and validated sensor values, saved to the to_import/ folder
    alongside sensor_datasets.csv, ready to upload to Makara. Name is
    fixed — Makara requires exactly "sensor_values.csv". Overwritten
    each run.

Dependencies
------------
pandas >= 1.3

Notes
-----
INPUT_CSVS is built automatically from MISSIONS and OUTPUT_DIR using
the same naming convention as reshape_ctd_for_makara.py. If the reshape
script is run on a different date than the merge script, update
RUN_DATE in DERIVED SETTINGS to match the date in the filenames.

The validation step ensures only rows known to sensor_datasets.csv
are retained in the final output.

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
# IMPORTS
# =============================================================================
import pandas as pd
import os
from datetime import datetime


# =============================================================================
# USER SETTINGS  — edit these before each run
# =============================================================================

# --- List of missions to merge ---
# Add or remove lines to include as many missions as needed.
# These must match the MISSION_NAME values used in reshape_ctd_for_makara.py.
MISSIONS = [
    "sg639_MHI_Apr2023",
    "sg679_MHI_May2023",
]

# --- Folder where reshaped sensor_values files are saved ---
# Must match OUTPUT_DIR in reshape_ctd_for_makara.py.
INPUT_DIR = "sensor_values_outputs"

# --- The sensor_datasets reference file from Makara ---
SENSOR_DATASETS_CSV = os.path.join("to_import", "sensor_datasets.csv")


# =============================================================================
# DERIVED SETTINGS  — built automatically from USER SETTINGS above
#                     edit only if file naming convention changes
# =============================================================================

# Date used to find the reshaped files — defaults to today.
# If reshape_ctd_for_makara.py was run on a different date, replace
# datetime.now().strftime("%Y%m%d") with that date as a string, e.g. "20261103"
RUN_DATE = datetime.now().strftime("%Y%m%d")

# Build the list of input filepaths from mission names and the shared output folder
INPUT_CSVS = [
    os.path.join(INPUT_DIR, "sensor_values_" + mission + "_" + RUN_DATE + ".csv")
    for mission in MISSIONS
]

# Output goes to the main folder
OUTPUT_CSV = os.path.join("to_import", "sensor_values.csv")

# =============================================================================
# HELPER FUNCTIONS
# =============================================================================

def load_csv(filepath, index, total):
    """
    Load one sensor_values CSV and print a brief summary.

    Parameters
    ----------
    filepath : str
        Path to the CSV file.
    index : int
        Which file this is in the list (1-based), for display purposes.
    total : int
        Total number of input files, for display purposes.

    Returns
    -------
    pd.DataFrame
    """
    print(f"  [{index}/{total}] Reading: {os.path.basename(filepath)}")
    df = pd.read_csv(filepath)
    df[["sensor_value_rejected", "sensor_value_comments"]] = df[
        ["sensor_value_rejected", "sensor_value_comments"]
    ].fillna("")
    deployments = sorted(df["deployment_code"].unique())
    print(f"         → {len(df):,} rows | deployments: {deployments}")
    return df


def merge_all(dataframes):
    """
    Stack a list of DataFrames into one tall table.

    Parameters
    ----------
    dataframes : list of pd.DataFrame
        All the loaded sensor_values tables.

    Returns
    -------
    pd.DataFrame
        Combined data with the index reset.
    """
    merged = pd.concat(dataframes, ignore_index=True)
    print(f"\n  → Combined total: {len(merged):,} rows from {len(dataframes)} file(s)")
    return merged


def validate_against_sensor_datasets(merged_df, sensor_datasets_df):
    """
    Remove any rows whose (deployment_code, sensor_dataset_code) pair is
    not present in sensor_datasets.csv, and report what was dropped.

    Parameters
    ----------
    merged_df : pd.DataFrame
        The merged sensor_values data.
    sensor_datasets_df : pd.DataFrame
        The sensor_datasets reference table from Makara.

    Returns
    -------
    pd.DataFrame
        Only the rows that passed validation.
    """
    # Build the set of valid pairs from sensor_datasets.csv
    valid_pairs = set(
        zip(
            sensor_datasets_df["deployment_code"],
            sensor_datasets_df["sensor_dataset_code"]
        )
    )

    print(f"\n  Valid (deployment, sensor) pairs in sensor_datasets.csv:")
    for pair in sorted(valid_pairs):
        print(f"    {pair[0]}  |  {pair[1]}")

    # Tag each row with its pair for comparison
    merged_df["_pair"] = list(zip(
        merged_df["deployment_code"],
        merged_df["sensor_dataset_code"]
    ))

    mask_valid = merged_df["_pair"].isin(valid_pairs)
    df_valid   = merged_df[mask_valid].copy()
    df_invalid = merged_df[~mask_valid].copy()

    # Report results
    if len(df_invalid) == 0:
        print(f"\n  ✓ All {len(df_valid):,} rows passed validation.")
    else:
        print(
            f"\n  ⚠ WARNING: {len(df_invalid):,} rows did NOT match "
            f"sensor_datasets.csv and were removed."
        )
        print("    Unmatched combinations:")
        for pair in sorted(df_invalid["_pair"].unique()):
            count = (df_invalid["_pair"] == pair).sum()
            print(f"      {pair[0]}  |  {pair[1]}  — {count:,} rows dropped")

    df_valid = df_valid.drop(columns=["_pair"])
    return df_valid


def print_summary(df):
    """
    Print row counts broken down by deployment and sensor type.

    Parameters
    ----------
    df : pd.DataFrame
        The validated, merged data.
    """
    print("\n  --- Row counts in final sensor_values.csv ---")
    summary = (
        df.groupby(["deployment_code", "sensor_dataset_code"])
        .size()
        .reset_index(name="row_count")
    )
    print(summary.to_string(index=False))
    print(f"\n  Total rows: {len(df):,}")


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
# MAIN
# =============================================================================

def main():
    print("=" * 60)
    print("  Merge and validate sensor_values CSV files")
    print("=" * 60)

    script_dir    = os.path.dirname(os.path.abspath(__file__))
    datasets_path = os.path.join(script_dir, SENSOR_DATASETS_CSV)
    output_path   = (
        OUTPUT_CSV if os.path.isabs(OUTPUT_CSV)
        else os.path.join(script_dir, OUTPUT_CSV)
    )

    # Step 1: Load all input files
    total = len(INPUT_CSVS)
    print(f"\n[1/4] Loading {total} sensor_values file(s) ...")
    dataframes = []
    for i, filepath in enumerate(INPUT_CSVS, start=1):
        resolved = (
            filepath if os.path.isabs(filepath)
            else os.path.join(script_dir, filepath)
        )
        dataframes.append(load_csv(resolved, i, total))

    print(f"  Total rows loaded: {sum(len(df) for df in dataframes)}")

    # Step 2: Merge
    print("\n[2/4] Merging ...")
    merged = merge_all(dataframes)

    # Step 3: Validate
    print("\n[3/4] Validating against sensor_datasets.csv ...")
    sensor_datasets = pd.read_csv(datasets_path)
    validated = validate_against_sensor_datasets(merged, sensor_datasets)

    # Step 4: Save
    print("\n[4/4] Saving output ...")
    print_summary(validated)
    save_output(validated, output_path)

    # Step 5: Preview
    print("\n--- Preview of first 6 rows ---")
    print(validated.head(6).to_string(index=False))

    print(f"\n✓ Done merging {len(MISSIONS)} mission(s). Upload sensor_values.csv to Makara.")
    print("=" * 60)


if __name__ == "__main__":
    main()


