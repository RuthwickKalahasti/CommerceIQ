# Delivery Risk Classification

Delivery risk classification compares Logistic Regression
and Random Forest using chronological validation.

Random Forest was selected by validation average precision.
The independent test contains 32,150 delivered orders.

Test ROC-AUC is approximately 0.619.
Average precision is approximately 0.075.
Precision is approximately 6.28 percent.
Recall is approximately 34.98 percent.

The model correctly identified 497 late deliveries,
generated 7,418 false positives and missed 924 late deliveries.

Risk scores are not calibrated probabilities.
The model is not reliable enough for automated operational use.
Only delivered orders with known outcomes were evaluated.
