# Business Anomaly Detection

Weekly anomaly detection uses rolling Z-scores and Isolation Forest.

The rolling statistical window is eight prior weeks.
The absolute Z-score threshold is three.
Isolation Forest contamination is configured at five percent.

The experiment analyzed 86 weeks and identified
19 combined flagged weeks, including five holdout flags.

Isolation Forest detected no holdout anomalies.
Anomaly flags are investigation signals, not confirmed fraud.
No ground truth anomaly labels are available.
