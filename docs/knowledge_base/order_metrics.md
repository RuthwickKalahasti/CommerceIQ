# Order and Cancellation Metrics

Total orders count distinct order records across all statuses.
Delivered orders are orders with delivered status.
Canceled orders are orders with canceled status.

Delivery rate equals delivered orders divided by total orders.
Cancellation rate equals canceled orders divided by total orders.

Order-level, item-level, payment-level and review-level
records have different grains.
Aggregate child records before joining them to orders
to avoid duplicated counts and financial values.
