CREATE SCHEMA IF NOT EXISTS analytics;

-- 1. ORDER-LEVEL ANALYTICAL VIEW

CREATE OR REPLACE VIEW analytics.v_orders AS
SELECT
    o.*,
    c.customer_unique_id,
    c.city AS customer_city,
    c.state AS customer_state,
    c.latitude AS customer_latitude,
    c.longitude AS customer_longitude,
    d.year,
    d.quarter,
    d.month,
    d.year_month,
    d.day_of_week,
    d.is_weekend
FROM gold.fact_orders o
JOIN gold.dim_customer c USING (customer_id)
JOIN gold.dim_date d USING (date_key);

-- 2. ITEM-LEVEL ANALYTICAL VIEW

CREATE OR REPLACE VIEW analytics.v_order_items AS
SELECT
    i.*,
    p.category,
    p.product_weight_kg,
    p.product_volume_cm3,
    s.city AS seller_city,
    s.state AS seller_state,
    c.state AS customer_state,
    c.customer_unique_id,
    d.full_date AS purchase_date,
    d.year_month,
    o.order_status,
    o.is_delivered,
    o.delivery_days,
    o.delivery_performance
FROM gold.fact_order_items i
JOIN gold.dim_product p USING (product_id)
JOIN gold.dim_seller s USING (seller_id)
JOIN gold.dim_customer c USING (customer_id)
JOIN gold.dim_date d USING (date_key)
JOIN gold.fact_orders o USING (order_id);

-- 3. EXECUTIVE KPI VIEW

CREATE OR REPLACE VIEW analytics.v_executive_kpis AS
SELECT
    COUNT(*) AS total_orders,
    COUNT(*) FILTER (
        WHERE is_delivered
    ) AS delivered_orders,
    COUNT(*) FILTER (
        WHERE is_canceled
    ) AS canceled_orders,
    COUNT(DISTINCT customer_unique_id) AS unique_customers,
    COUNT(DISTINCT customer_unique_id) FILTER (
        WHERE is_delivered
    ) AS delivered_customers,
    SUM(item_count) AS total_items,
    SUM(merchandise_value) AS total_merchandise_value,
    SUM(payment_total) AS total_recorded_payments,
    SUM(merchandise_value) FILTER (
        WHERE is_delivered
    ) AS delivered_gmv,
    SUM(payment_total) FILTER (
        WHERE is_delivered
    ) AS delivered_payments,
    SUM(freight_value) FILTER (
        WHERE is_delivered
    ) AS delivered_freight,
    ROUND(AVG(merchandise_value) FILTER (
        WHERE is_delivered
    ), 2) AS average_delivered_order_value,
    ROUND(
        100.0 * COUNT(*) FILTER (
            WHERE is_delivered
        ) / NULLIF(COUNT(*), 0), 2
    ) AS delivery_rate_pct,
    ROUND(
        100.0 * COUNT(*) FILTER (
            WHERE is_canceled
        ) / NULLIF(COUNT(*), 0), 2
    ) AS cancellation_rate_pct,
    ROUND(
        100.0 * COUNT(*) FILTER (
            WHERE delivery_performance = 'on_time'
        ) / NULLIF(
            COUNT(*) FILTER (
                WHERE delivery_performance IN ('on_time', 'late')
            ), 0
        ), 2
    ) AS on_time_delivery_pct,
    ROUND(AVG(delivery_days)::numeric, 2)
        AS average_delivery_days,
    ROUND(AVG(avg_review_score), 2)
        AS average_order_review_score,
    COUNT(*) FILTER (
        WHERE reconciliation_status <> 'matched'
    ) AS reconciliation_exceptions
FROM analytics.v_orders;

-- 4. MONTHLY SALES

CREATE OR REPLACE VIEW analytics.v_monthly_sales AS
WITH monthly AS (
    SELECT
        DATE_TRUNC('month', purchase_date)::date AS month_start,
        COUNT(*) AS total_orders,
        COUNT(*) FILTER (
            WHERE is_delivered
        ) AS delivered_orders,
        COUNT(DISTINCT customer_unique_id) FILTER (
            WHERE is_delivered
        ) AS unique_delivered_customers,
        SUM(merchandise_value) FILTER (
            WHERE is_delivered
        ) AS delivered_gmv,
        SUM(payment_total) FILTER (
            WHERE is_delivered
        ) AS delivered_payments,
        SUM(freight_value) FILTER (
            WHERE is_delivered
        ) AS delivered_freight,
        ROUND(AVG(merchandise_value) FILTER (
            WHERE is_delivered
        ), 2) AS average_order_value
    FROM analytics.v_orders
    GROUP BY 1
),
calendar AS (
    SELECT GENERATE_SERIES(
        MIN(month_start)::timestamp,
        MAX(month_start)::timestamp,
        INTERVAL '1 month'
    )::date AS month_start
    FROM monthly
),
series AS (
    SELECT
        c.month_start,
        COALESCE(m.total_orders, 0) AS total_orders,
        COALESCE(m.delivered_orders, 0) AS delivered_orders,
        COALESCE(m.unique_delivered_customers, 0)
            AS unique_delivered_customers,
        COALESCE(m.delivered_gmv, 0) AS delivered_gmv,
        COALESCE(m.delivered_payments, 0) AS delivered_payments,
        COALESCE(m.delivered_freight, 0) AS delivered_freight,
        m.average_order_value
    FROM calendar c
    LEFT JOIN monthly m USING (month_start)
),
growth AS (
    SELECT *,
        LAG(delivered_gmv) OVER (
            ORDER BY month_start
        ) AS previous_month_gmv,
        LAG(delivered_gmv, 12) OVER (
            ORDER BY month_start
        ) AS previous_year_gmv,
        AVG(delivered_gmv) OVER (
            ORDER BY month_start
            ROWS BETWEEN 2 PRECEDING AND CURRENT ROW
        ) AS rolling_3_month_gmv
    FROM series
)
SELECT *,
    ROUND(
        100.0 * (delivered_gmv - previous_month_gmv)
        / NULLIF(previous_month_gmv, 0), 2
    ) AS mom_growth_pct,
    ROUND(
        100.0 * (delivered_gmv - previous_year_gmv)
        / NULLIF(previous_year_gmv, 0), 2
    ) AS yoy_growth_pct
FROM growth;

-- 5. DAILY SALES

CREATE OR REPLACE VIEW analytics.v_daily_sales AS
SELECT
    purchase_date,
    COUNT(*) AS total_orders,
    COUNT(*) FILTER (
        WHERE is_delivered
    ) AS delivered_orders,
    COALESCE(SUM(merchandise_value) FILTER (
        WHERE is_delivered
    ), 0) AS delivered_gmv,
    COALESCE(SUM(payment_total) FILTER (
        WHERE is_delivered
    ), 0) AS delivered_payments
FROM analytics.v_orders
GROUP BY purchase_date;

-- 6. CUSTOMER PERFORMANCE

CREATE OR REPLACE VIEW analytics.v_customer_performance AS
SELECT
    customer_unique_id,
    MIN(purchase_date) AS first_purchase_date,
    MAX(purchase_date) AS last_purchase_date,
    COUNT(*) AS delivered_orders,
    SUM(item_count) AS purchased_items,
    SUM(merchandise_value) AS historical_merchandise_value,
    SUM(payment_total) AS historical_recorded_payments,
    ROUND(AVG(merchandise_value), 2) AS average_order_value,
    ROUND(AVG(avg_review_score), 2) AS average_review_score,
    COUNT(*) > 1 AS is_repeat_customer
FROM analytics.v_orders
WHERE is_delivered
GROUP BY customer_unique_id;

-- 7. PRODUCT CATEGORY PERFORMANCE

CREATE OR REPLACE VIEW analytics.v_category_performance AS
SELECT
    category,
    COUNT(*) AS items_sold,
    COUNT(DISTINCT order_id) AS distinct_orders,
    COUNT(DISTINCT product_id) AS distinct_products,
    COUNT(DISTINCT seller_id) AS distinct_sellers,
    SUM(merchandise_value) AS delivered_gmv,
    SUM(freight_value) AS freight_value,
    ROUND(AVG(merchandise_value), 2) AS average_item_value,
    ROUND(
        100.0 * SUM(freight_value)
        / NULLIF(SUM(item_total_value), 0), 2
    ) AS freight_share_pct
FROM analytics.v_order_items
WHERE is_delivered
GROUP BY category;

-- 8. PRODUCT PERFORMANCE

CREATE OR REPLACE VIEW analytics.v_product_performance AS
SELECT
    product_id,
    category,
    COUNT(*) AS items_sold,
    COUNT(DISTINCT order_id) AS distinct_orders,
    SUM(merchandise_value) AS delivered_gmv,
    SUM(freight_value) AS freight_value,
    ROUND(AVG(merchandise_value), 2) AS average_item_value
FROM analytics.v_order_items
WHERE is_delivered
GROUP BY product_id, category;

-- 9. SELLER PERFORMANCE

CREATE OR REPLACE VIEW analytics.v_seller_performance AS
WITH seller_orders AS (
    SELECT DISTINCT
        seller_id,
        order_id,
        delivery_performance,
        delivery_days
    FROM analytics.v_order_items
    WHERE is_delivered
),
delivery AS (
    SELECT
        seller_id,
        COUNT(*) AS delivered_orders,
        ROUND(AVG(delivery_days)::numeric, 2)
            AS average_delivery_days,
        ROUND(
            100.0 * COUNT(*) FILTER (
                WHERE delivery_performance = 'on_time'
            ) / NULLIF(
                COUNT(*) FILTER (
                    WHERE delivery_performance IN ('on_time', 'late')
                ), 0
            ), 2
        ) AS associated_order_on_time_pct
    FROM seller_orders
    GROUP BY seller_id
),
sales AS (
    SELECT
        seller_id,
        seller_state,
        COUNT(*) AS items_sold,
        COUNT(DISTINCT product_id) AS distinct_products,
        SUM(merchandise_value) AS delivered_gmv,
        SUM(freight_value) AS freight_value
    FROM analytics.v_order_items
    WHERE is_delivered
    GROUP BY seller_id, seller_state
)
SELECT
    s.*,
    d.delivered_orders,
    d.average_delivery_days,
    d.associated_order_on_time_pct,
    DENSE_RANK() OVER (
        ORDER BY s.delivered_gmv DESC
    ) AS gmv_rank
FROM sales s
JOIN delivery d USING (seller_id);

-- 10. GEOGRAPHIC PERFORMANCE

CREATE OR REPLACE VIEW analytics.v_state_performance AS
SELECT
    customer_state,
    COUNT(*) AS total_orders,
    COUNT(*) FILTER (
        WHERE is_delivered
    ) AS delivered_orders,
    COUNT(DISTINCT customer_unique_id) FILTER (
        WHERE is_delivered
    ) AS unique_delivered_customers,
    SUM(merchandise_value) FILTER (
        WHERE is_delivered
    ) AS delivered_gmv,
    ROUND(AVG(delivery_days)::numeric, 2)
        AS average_delivery_days,
    ROUND(
        100.0 * COUNT(*) FILTER (
            WHERE delivery_performance = 'on_time'
        ) / NULLIF(
            COUNT(*) FILTER (
                WHERE delivery_performance IN ('on_time', 'late')
            ), 0
        ), 2
    ) AS on_time_delivery_pct
FROM analytics.v_orders
GROUP BY customer_state;

-- 11. LOGISTICS PERFORMANCE

CREATE OR REPLACE VIEW analytics.v_monthly_logistics AS
SELECT
    year_month,
    COUNT(*) FILTER (
        WHERE is_delivered
    ) AS delivered_orders,
    COUNT(*) FILTER (
        WHERE delivery_performance = 'on_time'
    ) AS on_time_orders,
    COUNT(*) FILTER (
        WHERE delivery_performance = 'late'
    ) AS late_orders,
    COUNT(*) FILTER (
        WHERE is_delivered
        AND delivery_days IS NULL
    ) AS missing_delivery_duration,
    ROUND(AVG(delivery_days)::numeric, 2)
        AS average_delivery_days,
    ROUND(
        PERCENTILE_CONT(0.5) WITHIN GROUP (
            ORDER BY delivery_days
        )::numeric, 2
    ) AS median_delivery_days,
    ROUND(
        PERCENTILE_CONT(0.9) WITHIN GROUP (
            ORDER BY delivery_days
        )::numeric, 2
    ) AS p90_delivery_days,
    ROUND(
        AVG(delivery_delay_days) FILTER (
            WHERE delivery_performance = 'late'
        )::numeric, 2
    ) AS average_late_days,
    ROUND(
        100.0 * COUNT(*) FILTER (
            WHERE delivery_performance = 'on_time'
        ) / NULLIF(
            COUNT(*) FILTER (
                WHERE delivery_performance IN ('on_time', 'late')
            ), 0
        ), 2
    ) AS on_time_delivery_pct
FROM analytics.v_orders
GROUP BY year_month;

-- 12. PAYMENT PERFORMANCE

CREATE OR REPLACE VIEW analytics.v_payment_performance AS
SELECT
    payment_type,
    COUNT(*) AS payment_records,
    COUNT(DISTINCT order_id) AS distinct_orders,
    SUM(payment_value) AS recorded_payment_value,
    ROUND(AVG(payment_value), 2) AS average_payment_value,
    ROUND(AVG(payment_installments), 2)
        AS average_installments,
    ROUND(
        100.0 * SUM(payment_value)
        / NULLIF(SUM(SUM(payment_value)) OVER (), 0), 2
    ) AS payment_value_share_pct
FROM gold.fact_payments
GROUP BY payment_type;

-- 13. FINANCIAL RECONCILIATION

CREATE OR REPLACE VIEW analytics.v_reconciliation AS
SELECT
    reconciliation_status,
    COUNT(*) AS order_count,
    SUM(item_total) AS item_total,
    SUM(payment_total) AS payment_total,
    SUM(payment_difference) AS comparable_net_difference,
    SUM(ABS(payment_difference)) AS comparable_absolute_difference
FROM gold.fact_orders
GROUP BY reconciliation_status;

-- 14. REVIEW PERFORMANCE

CREATE OR REPLACE VIEW analytics.v_review_performance AS
SELECT
    review_score,
    sentiment_category,
    COUNT(*) AS review_records,
    COUNT(DISTINCT order_id) AS reviewed_orders,
    COUNT(*) FILTER (
        WHERE has_review_comment
    ) AS reviews_with_comments,
    ROUND(AVG(review_response_hours), 2)
        AS average_review_response_hours
FROM gold.fact_reviews
GROUP BY review_score, sentiment_category;
