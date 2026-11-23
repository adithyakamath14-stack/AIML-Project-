import pandas as pd

file_path = "dataset/online_retail_II.xlsx"

# sheet_name=None loads EVERY sheet into a dictionary: {sheet name: DataFrame}
sheets = pd.read_excel(file_path, sheet_name=None)

for name, sheet_df in sheets.items():
    print(f"Sheet '{name}': {sheet_df.shape}")

# Stack the sheets on top of each other to make one DataFrame
df = pd.concat(sheets.values(), ignore_index=True)

print("\n--- COMBINED DATASET SIZE ---")
print(df.shape)

# Save a combined copy. The original Excel file is not modified.
df.to_csv("dataset/online_retail_combined.csv", index=False)
print("\nSaved: dataset/online_retail_combined.csv")
