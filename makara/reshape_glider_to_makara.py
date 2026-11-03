"""
reshape_glider_to_makara.py
============================
PURPOSE
-------
This script reads a glider CTD data file (wide format, one row per timestamp
with multiple measurements across columns) and reshapes it into the long format
required by the Makara database as sensor_values.csv.

Each row in the output represents ONE measurement value for ONE variable at
ONE point in time — matching the structure Makara expects.

HOW TO USE THIS SCRIPT
-----------------------
See the README section at the bottom of this file, or jump straight to
"USER SETTINGS" below to configure it for your deployment.

REQUIRED INPUT FILES
--------------------
1. A glider CTD CSV file, e.g.:
       sg639_MHI_Apr2023_CTD.csv
   Expected columns (at minimum):
       DateTime_UTC, Depth_m, Temperature_C, Salinity_PSU

2. The script itself does NOT need sensor_datasets.csv — the mapping from
   CTD column names to Makara sensor_dataset_codes is defined in USER SETTINGS.

OUTPUT
------
   sensor_values.csv  — in the same folder as this script, ready to upload to Makara.

COLUMNS IN THE OUTPUT
---------------------
   organization_code       : e.g. "OSU"
   deployment_code         : e.g. "OSU_SG639_MHI_APR2023"
   sensor_dataset_code     : one of TEMP_DATA, SALINITY_DATA, DEPTH_DATA
   sensor_value_datetime   : ISO 8601 format, e.g. "2023-04-11T20:35:00"
   sensor_value_value      : the numeric measurement
   sensor_value_rejected   : always blank (empty) unless you flag bad data
   sensor_value_comments   : always blank unless you add notes

DEPENDENCIES
------------
   Python 3.8 or newer
   pandas  (install with:  pip install pandas)
"""

# =============================================================================
# IMPORTS  — standard libraries that do the heavy lifting
# =============================================================================
import pandas as pd   # for reading and reshaping CSV data
import os             # for building file paths


# =============================================================================
# USER SETTINGS  — edit these values to match your deployment
# =============================================================================
# --- Mission name (used to build file paths and Makara codes) ---
MISSION_NAME = "sg679_MHI_May2023"

# --- Input file ---
# Full path OR just the filename if the CSV is in the same folder as this script.
INPUT_CSV = MISSION_NAME + "_CTD.csv"

# --- Output file ---
# Where to write the reshaped data. By default it goes in the same folder.
# OUTPUT_CSV = "sensor_values_sg639_MHI_Apr2023.csv"
from datetime import datetime
OUTPUT_CSV = "sensor_values_" + MISSION_NAME + "_" + datetime.now().strftime("%Y%m%d") + ".csv"

# --- Makara identifiers for this deployment ---
ORGANIZATION_CODE = "OSU"
DEPLOYMENT_CODE   = "OSU" + MISSION_NAME.upper()

# --- Column name of the timestamp in the input file ---
DATETIME_COLUMN = "DateTime_UTC"

# --- Mapping: input column name  →  Makara sensor_dataset_code ---
# Left side  : the column name exactly as it appears in the glider CSV header
# Right side : the sensor_dataset_code from Makara's sensor_datasets table
#
# Add or remove rows here if your deployment has different columns.
VARIABLE_MAP = {
    "Temperature_C": "TEMP_DATA",
    "Salinity_PSU":  "SALINITY_DATA",
    "Depth_m":       "DEPTH_DATA",
}

# --- Datetime output format ---
# ISO 8601 is the standard Makara expects.
# "%Y-%m-%dT%H:%M:%S" produces e.g. "2023-04-11T20:35:00"
# Change only if Makara ever requests a different format.
DATETIME_FORMAT = "%Y-%m-%dT%H:%M:%S"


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
    output_path = OUTPUT_CSV if os.path.isabs(OUTPUT_CSV) else os.path.join(script_dir, OUTPUT_CSV)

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

    # Step 5: Save the result
    print("\n[4/4] Saving output ...")
    save_output(df_long, output_path)

    # Step 6: Print a preview so you can sanity-check the output
    print("\n--- Preview of first 6 rows ---")
    print(df_long.head(6).to_string(index=False))
    print("\n--- Row counts by sensor_dataset_code ---")
    print(df_long["sensor_dataset_code"].value_counts().to_string())

    print("\n✓ Done! Upload", os.path.basename(output_path), "to Makara.")
    print("=" * 60)


# This guard ensures main() only runs when you execute the script directly,
# not when another script imports it as a module.
if __name__ == "__main__":
    main()


# =============================================================================
# README — STEP-BY-STEP INSTRUCTIONS FOR FIRST-TIME PYTHON USERS
# =============================================================================
"""
HOW TO RUN THIS SCRIPT FROM SCRATCH
=====================================

STEP 1 — Install Python
------------------------
  If you don't have Python installed:
  1. Go to https://www.python.org/downloads/
  2. Click the yellow "Download Python 3.x.x" button.
  3. Run the installer. On Windows, CHECK the box that says
     "Add Python to PATH" before clicking Install.
  4. After installation, open a terminal (see Step 2) and type:
         python --version
     You should see something like "Python 3.11.4".

STEP 2 — Open a terminal
--------------------------
  Windows : Press Win+R, type "cmd", press Enter.
            Or search for "Command Prompt" in the Start menu.
  Mac     : Press Cmd+Space, type "Terminal", press Enter.
  Linux   : Press Ctrl+Alt+T, or search for "Terminal".

STEP 3 — Install the pandas library
-------------------------------------
  In the terminal, type exactly:
      pip install pandas
  Press Enter. You'll see text scrolling — that's normal.
  Wait for the "Successfully installed" message.
  (You only need to do this once on each computer.)

STEP 4 — Put your files in one folder
---------------------------------------
  Create a folder anywhere, e.g. "glider_makara" on your Desktop.
  Put these two files into that folder:
    • this script:   reshape_glider_to_makara.py
    • the glider CSV: sg639_MHI_Apr2023_CTD.csv
              (or whatever your input file is named)

STEP 5 — Edit USER SETTINGS at the top of this script
--------------------------------------------------------
  Open reshape_glider_to_makara.py in any text editor (Notepad on Windows,
  TextEdit on Mac, or VS Code if you have it).

  Find the section labelled "USER SETTINGS" and update:
    INPUT_CSV        → the exact filename of your glider CSV
    ORGANIZATION_CODE → e.g. "OSU"
    DEPLOYMENT_CODE  → e.g. "OSU_SG679_MHI_MAY2023" for a different deployment
    VARIABLE_MAP     → update if your column names differ

  Save the file.

STEP 6 — Navigate to your folder in the terminal
--------------------------------------------------
  In the terminal, type:
      cd path/to/your/folder
  For example:
      cd C:\\Users\\YourName\\Desktop\\glider_makara    (Windows)
      cd ~/Desktop/glider_makara                        (Mac/Linux)
  Tip: you can drag the folder onto the terminal window and it will
  fill in the path for you on most systems.

STEP 7 — Run the script
------------------------
  Type:
      python reshape_glider_to_makara.py
  Press Enter.

  You should see progress messages like:
      ========================================
        Glider CTD → Makara sensor_values reshaper
      ========================================
      [1/4] Loading input data ...
        Reading: sg639_MHI_Apr2023_CTD.csv
        → Loaded 465,162 rows and 9 columns.
      ...
      ✓ Done! Upload sensor_values.csv to Makara.

STEP 8 — Find your output
--------------------------
  The file sensor_values.csv will appear in the same folder.
  Open it in Excel or a text editor to verify it looks right,
  then upload it to Makara.

TROUBLESHOOTING
---------------
  "python is not recognized" (Windows)
      → Python is not on your PATH. Re-run the Python installer and
        check "Add Python to PATH", or use "python3" instead of "python".

  "ModuleNotFoundError: No module named 'pandas'"
      → Run:  pip install pandas
        If that fails, try:  pip3 install pandas

  "FileNotFoundError: [Errno 2] No such file or directory"
      → The script can't find your input file.
        Make sure INPUT_CSV at the top of this script matches your file's
        exact name (including capitalisation) and that the file is in the
        same folder as the script.

  "ValueError: These columns from VARIABLE_MAP were not found..."
      → Your CTD file uses different column names.
        Open the CSV in Excel, check the exact header names, and update
        VARIABLE_MAP in USER SETTINGS to match.

  Timestamps look wrong in the output
      → Check DATETIME_FORMAT in USER SETTINGS.
        The default "%Y-%m-%dT%H:%M:%S" handles "4/11/2023 20:35" input.
        If your input format is different, pandas will usually auto-detect it,
        but you can open an issue with the glider lab if needed.
"""
