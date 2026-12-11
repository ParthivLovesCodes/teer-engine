import pandas as pd
from sqlalchemy import create_engine

# 1. Connect to your Render Cloud Database
DB_URL = "postgresql://neondb_owner:npg_nxf3akPsF8Rg@ep-bitter-rice-birvi7w8-pooler.c-5.ap-southeast-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require"
engine = create_engine(DB_URL)

print("Connecting to database...")

# 2. Read and clean the 'shillong.csv' file
with open("shillong.csv", "r") as f:
    lines = f.readlines()

# Clean the weird quotes and split the columns
data = [line.strip().replace('"', '').split(',') for line in lines if line.strip()]

# Create the dataframe, ignoring the first header row
df = pd.DataFrame(data[1:], columns=['result_date', 'fr', 'sr'])

# 3. Format data perfectly for the database
df['city'] = 'Shillong'
df['result_date'] = pd.to_datetime(df['result_date'], format='%d-%m-%Y').dt.strftime('%Y-%m-%d')
df['fr'] = df['fr'].astype(int)
df['sr'] = df['sr'].astype(int)

# Reorder columns to match your backend logic
df = df[['city', 'result_date', 'fr', 'sr']]

# 4. Upload to the cloud
print(f"Uploading {len(df)} historical records to the cloud...")
df.to_sql('teer_results', engine, if_exists='append', index=False)

print("✅ All historical data successfully uploaded!")