from pathlib import Path
import shutil
import kagglehub

DATASET = "olistbr/brazilian-ecommerce"
TARGET = Path("data/raw")

TARGET.mkdir(parents=True, exist_ok=True)

print("Downloading Olist e-commerce dataset...")

source = Path(kagglehub.dataset_download(DATASET))

files = sorted(source.rglob("*.csv"))

if not files:
    raise RuntimeError("No CSV files found in downloaded dataset.")

for file in files:
    destination = TARGET / file.name
    shutil.copy2(file, destination)
    size_mb = destination.stat().st_size / (1024 * 1024)
    print(f"{file.name}: {size_mb:.2f} MB")

print(f"\nTotal CSV files: {len(files)}")
print("Dataset acquisition completed.")
