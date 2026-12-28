# Data Quality and Reconciliation

The raw dataset contains nine CSV files and 1,550,922 records.
The ETL process removed 261,831 exact geolocation duplicates.
The cleaned warehouse contains 1,289,091 source-level records.

The data quality framework executed 38 checks:
30 passed, eight warnings and zero failures.

Warnings include repeated review identifiers, missing delivery
timestamps, invalid carrier timestamps, missing translations,
payment reconciliation differences and missing child records.

Warnings are preserved and documented rather than silently
changing financial values or deleting valid business records.
