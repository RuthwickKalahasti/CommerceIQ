-- 1. RFM CUSTOMER SEGMENTATION

CREATE OR REPLACE VIEW analytics.v_customer_rfm AS
WITH reference_date AS (
    SELECT MAX(purchase_date) + 1 AS as_of_date
    FROM analytics.v_orders
    WHERE is_delivered
),
rfm AS (
    SELECT
        c.customer_unique_id,
        r.as_of_date,
        r.as_of_date - c.last_purchase_date AS recency_days,
        c.delivered_orders AS frequency,
        c.historical_merchandise_value AS monetary_value
    FROM analytics.v_customer_performance c
    CROSS JOIN reference_date r
),
scores AS (
    SELECT *,
        GREATEST(
            1,
            5 - FLOOR(
                PERCENT_RANK() OVER (
                    ORDER BY recency_days
                ) * 5
            )::integer
        ) AS r_score,
        CASE
            WHEN frequency >= 5 THEN 5
            WHEN frequency = 4 THEN 4
            WHEN frequency = 3 THEN 3
            WHEN frequency = 2 THEN 2
            ELSE 1
        END AS f_score,
        LEAST(
            5,
            1 + FLOOR(
                PERCENT_RANK() OVER (
                    ORDER BY monetary_value NULLS FIRST
                ) * 5
            )::integer
        ) AS m_score
    FROM rfm
)
SELECT *,
    CONCAT(r_score, f_score, m_score) AS rfm_code,
    CASE
        WHEN r_score >= 4 AND f_score >= 3
            AND m_score >= 4 THEN 'Champions'
        WHEN r_score >= 3 AND f_score >= 2
            THEN 'Active Repeat Customers'
        WHEN r_score <= 2 AND f_score >= 2
            THEN 'At Risk Repeat Customers'
        WHEN r_score >= 4 AND f_score = 1
            AND m_score >= 4 THEN 'Recent High Value'
        WHEN r_score >= 4 AND f_score = 1
            THEN 'Recent One Time Buyers'
        WHEN r_score <= 2 AND m_score >= 4
            THEN 'Inactive High Value'
        WHEN r_score <= 2
            THEN 'Inactive One Time Buyers'
        ELSE 'Other Customers'
    END AS customer_segment
FROM scores;

-- 2. RFM SEGMENT SUMMARY

CREATE OR REPLACE VIEW analytics.v_rfm_summary AS
SELECT
    customer_segment,
    COUNT(*) AS customer_count,
    ROUND(AVG(recency_days), 2) AS avg_recency_days,
    ROUND(AVG(frequency), 2) AS avg_frequency,
    ROUND(AVG(monetary_value), 2) AS avg_monetary_value,
    SUM(monetary_value) AS total_monetary_value,
    ROUND(
        100.0 * COUNT(*)
        / NULLIF(SUM(COUNT(*)) OVER (), 0), 2
    ) AS customer_share_pct,
    ROUND(
        100.0 * SUM(monetary_value)
        / NULLIF(SUM(SUM(monetary_value)) OVER (), 0), 2
    ) AS monetary_share_pct
FROM analytics.v_customer_rfm
GROUP BY customer_segment;

-- 3. CUSTOMER COHORT RETENTION

CREATE OR REPLACE VIEW analytics.v_cohort_retention AS
WITH bounds AS (
    SELECT
        DATE_TRUNC(
            'month', MAX(purchase_date)
        )::date AS last_observed_month
    FROM analytics.v_orders
),
activity AS (
    SELECT DISTINCT
        customer_unique_id,
        DATE_TRUNC('month', purchase_date)::date AS activity_month
    FROM analytics.v_orders
    WHERE is_delivered
),
first_purchase AS (
    SELECT
        customer_unique_id,
        MIN(activity_month) AS cohort_month
    FROM activity
    GROUP BY customer_unique_id
),
cohort_sizes AS (
    SELECT
        cohort_month,
        COUNT(*) AS cohort_size
    FROM first_purchase
    GROUP BY cohort_month
),
retained AS (
    SELECT
        f.cohort_month,
        a.activity_month,
        COUNT(*) AS active_customers
    FROM activity a
    JOIN first_purchase f USING (customer_unique_id)
    GROUP BY 1, 2
),
calendar AS (
    SELECT
        c.cohort_month,
        c.cohort_size,
        g.activity_month::date AS activity_month,
        b.last_observed_month
    FROM cohort_sizes c
    CROSS JOIN bounds b
    CROSS JOIN LATERAL GENERATE_SERIES(
        c.cohort_month::timestamp,
        b.last_observed_month::timestamp,
        INTERVAL '1 month'
    ) AS g(activity_month)
)
SELECT
    c.cohort_month,
    c.activity_month,
    (
        EXTRACT(YEAR FROM AGE(
            c.activity_month, c.cohort_month
        )) * 12
        + EXTRACT(MONTH FROM AGE(
            c.activity_month, c.cohort_month
        ))
    )::integer AS month_number,
    c.cohort_size,
    COALESCE(r.active_customers, 0) AS active_customers,
    ROUND(
        100.0 * COALESCE(r.active_customers, 0)
        / NULLIF(c.cohort_size, 0), 2
    ) AS retention_pct,
    c.activity_month = c.last_observed_month
        AS boundary_month
FROM calendar c
LEFT JOIN retained r
    ON c.cohort_month = r.cohort_month
    AND c.activity_month = r.activity_month;

-- 4. CATEGORY PARETO ANALYSIS

CREATE OR REPLACE VIEW analytics.v_category_pareto AS
WITH ranked AS (
    SELECT
        category,
        delivered_gmv,
        items_sold,
        ROW_NUMBER() OVER (
            ORDER BY delivered_gmv DESC, category
        ) AS category_rank,
        SUM(delivered_gmv) OVER () AS total_gmv,
        SUM(delivered_gmv) OVER (
            ORDER BY delivered_gmv DESC, category
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
        ) AS cumulative_gmv
    FROM analytics.v_category_performance
)
SELECT *,
    ROUND(
        100.0 * delivered_gmv
        / NULLIF(total_gmv, 0), 2
    ) AS gmv_share_pct,
    ROUND(
        100.0 * cumulative_gmv
        / NULLIF(total_gmv, 0), 2
    ) AS cumulative_gmv_pct,
    CASE
        WHEN cumulative_gmv - delivered_gmv < total_gmv * 0.8
            THEN 'A - Core Categories'
        WHEN cumulative_gmv - delivered_gmv < total_gmv * 0.95
            THEN 'B - Supporting Categories'
        ELSE 'C - Long Tail'
    END AS abc_class
FROM ranked;

-- 5. SELLER CONCENTRATION

CREATE OR REPLACE VIEW analytics.v_seller_concentration AS
WITH ranked AS (
    SELECT
        seller_id,
        seller_state,
        delivered_gmv,
        delivered_orders,
        ROW_NUMBER() OVER (
            ORDER BY delivered_gmv DESC, seller_id
        ) AS seller_rank,
        SUM(delivered_gmv) OVER () AS total_gmv,
        SUM(delivered_gmv) OVER (
            ORDER BY delivered_gmv DESC, seller_id
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
        ) AS cumulative_gmv
    FROM analytics.v_seller_performance
)
SELECT *,
    ROUND(
        100.0 * delivered_gmv
        / NULLIF(total_gmv, 0), 4
    ) AS gmv_share_pct,
    ROUND(
        100.0 * cumulative_gmv
        / NULLIF(total_gmv, 0), 2
    ) AS cumulative_gmv_pct
FROM ranked;

-- 6. DELIVERY PERFORMANCE VS CUSTOMER SATISFACTION

CREATE OR REPLACE VIEW analytics.v_delivery_review_impact AS
WITH classified AS (
    SELECT *,
        CASE
            WHEN delivery_delay_days <= 0
                THEN 'On Time or Early'
            WHEN delivery_delay_days <= 3
                THEN '1-3 Days Late'
            WHEN delivery_delay_days <= 7
                THEN '4-7 Days Late'
            WHEN delivery_delay_days <= 14
                THEN '8-14 Days Late'
            ELSE '15+ Days Late'
        END AS delay_group,
        CASE
            WHEN delivery_delay_days <= 0 THEN 1
            WHEN delivery_delay_days <= 3 THEN 2
            WHEN delivery_delay_days <= 7 THEN 3
            WHEN delivery_delay_days <= 14 THEN 4
            ELSE 5
        END AS sort_order
    FROM analytics.v_orders
    WHERE is_delivered
        AND delivery_delay_days IS NOT NULL
)
SELECT
    delay_group,
    sort_order,
    COUNT(*) AS delivered_orders,
    COUNT(avg_review_score) AS reviewed_orders,
    ROUND(AVG(avg_review_score), 2)
        AS average_review_score,
    ROUND(AVG(delivery_days)::numeric, 2)
        AS average_delivery_days,
    ROUND(
        100.0 * COUNT(*) FILTER (
            WHERE avg_review_score <= 2
        ) / NULLIF(COUNT(avg_review_score), 0), 2
    ) AS low_rating_order_pct
FROM classified
GROUP BY delay_group, sort_order;

-- 7. PAYMENT INSTALLMENT BEHAVIOR

CREATE OR REPLACE VIEW analytics.v_payment_installments AS
WITH classified AS (
    SELECT *,
        CASE
            WHEN payment_installments = 0 THEN 'Zero'
            WHEN payment_installments = 1 THEN 'Single'
            WHEN payment_installments <= 3 THEN '2-3'
            WHEN payment_installments <= 6 THEN '4-6'
            WHEN payment_installments <= 12 THEN '7-12'
            ELSE '13+'
        END AS installment_group
    FROM gold.fact_payments
)
SELECT
    payment_type,
    installment_group,
    COUNT(*) AS payment_records,
    COUNT(DISTINCT order_id) AS distinct_orders,
    SUM(payment_value) AS recorded_payment_value,
    ROUND(AVG(payment_value), 2)
        AS average_payment_value
FROM classified
GROUP BY payment_type, installment_group;

-- 8. GEOGRAPHIC LOGISTICS

CREATE OR REPLACE VIEW analytics.v_geographic_logistics AS
WITH routes AS (
    SELECT
        seller_state,
        customer_state,
        order_id,
        SUM(freight_value) AS route_freight,
        SUM(merchandise_value) AS route_gmv,
        MAX(delivery_days) AS delivery_days,
        MAX(delivery_performance) AS delivery_performance
    FROM analytics.v_order_items
    WHERE is_delivered
    GROUP BY seller_state, customer_state, order_id
)
SELECT
    seller_state,
    customer_state,
    COUNT(*) AS associated_orders,
    SUM(route_gmv) AS delivered_gmv,
    SUM(route_freight) AS freight_value,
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
FROM routes
GROUP BY seller_state, customer_state;

-- 9. CUSTOMER VALUE CONCENTRATION

CREATE OR REPLACE VIEW analytics.v_customer_value_distribution AS
WITH ranked AS (
    SELECT
        customer_unique_id,
        historical_merchandise_value,
        delivered_orders,
        NTILE(10) OVER (
            ORDER BY historical_merchandise_value DESC,
                customer_unique_id
        ) AS value_decile
    FROM analytics.v_customer_performance
)
SELECT
    value_decile,
    COUNT(*) AS customer_count,
    SUM(delivered_orders) AS delivered_orders,
    SUM(historical_merchandise_value) AS merchandise_value,
    ROUND(AVG(historical_merchandise_value), 2)
        AS average_customer_value,
    ROUND(
        100.0 * SUM(historical_merchandise_value)
        / NULLIF(
            SUM(SUM(historical_merchandise_value)) OVER (), 0
        ), 2
    ) AS value_share_pct
FROM ranked
GROUP BY value_decile;

-- 10. DELIVERY AND REVIEW CORRELATION

CREATE OR REPLACE VIEW analytics.v_delivery_correlation AS
SELECT
    COUNT(*) AS paired_observations,
    CORR(
        delivery_days,
        avg_review_score::double precision
    ) AS duration_review_correlation,
    CORR(
        delivery_delay_days,
        avg_review_score::double precision
    ) AS delay_review_correlation
FROM analytics.v_orders
WHERE is_delivered
    AND delivery_days IS NOT NULL
    AND delivery_delay_days IS NOT NULL
    AND avg_review_score IS NOT NULL;
