CREATE SCHEMA IF NOT EXISTS gold;

-- 1. DATE DIMENSION

CREATE TABLE gold.dim_date AS
WITH bounds AS (
    SELECT
        MIN(purchase_date) AS min_date,
        GREATEST(
            MAX(purchase_date),
            MAX(order_estimated_delivery_date)::date,
            MAX(order_delivered_customer_date)::date
        ) AS max_date
    FROM silver.orders
)
SELECT
    TO_CHAR(d, 'YYYYMMDD')::integer AS date_key,
    d::date AS full_date,
    EXTRACT(YEAR FROM d)::integer AS year,
    EXTRACT(QUARTER FROM d)::integer AS quarter,
    EXTRACT(MONTH FROM d)::integer AS month,
    TO_CHAR(d, 'FMMonth') AS month_name,
    TO_CHAR(d, 'YYYY-MM') AS year_month,
    EXTRACT(WEEK FROM d)::integer AS week_number,
    EXTRACT(ISODOW FROM d)::integer AS day_of_week,
    TO_CHAR(d, 'FMDay') AS day_name,
    EXTRACT(ISODOW FROM d) IN (6, 7) AS is_weekend
FROM bounds
CROSS JOIN LATERAL GENERATE_SERIES(
    min_date::timestamp,
    max_date::timestamp,
    INTERVAL '1 day'
) AS dates(d);

ALTER TABLE gold.dim_date ADD PRIMARY KEY (date_key);
ALTER TABLE gold.dim_date ADD UNIQUE (full_date);

-- 2. GEOGRAPHY DIMENSION

CREATE TABLE gold.dim_geography AS
WITH valid_geo AS (
    SELECT *
    FROM silver.geolocation
    WHERE valid_coordinates = TRUE
),
city_frequency AS (
    SELECT
        geolocation_zip_code_prefix AS zip_code_prefix,
        geolocation_state AS state,
        geolocation_city AS city,
        COUNT(*) AS frequency
    FROM valid_geo
    GROUP BY 1, 2, 3
),
ranked_cities AS (
    SELECT *,
        ROW_NUMBER() OVER (
            PARTITION BY zip_code_prefix, state
            ORDER BY frequency DESC, city
        ) AS city_rank
    FROM city_frequency
),
coordinates AS (
    SELECT
        geolocation_zip_code_prefix AS zip_code_prefix,
        geolocation_state AS state,
        PERCENTILE_CONT(0.5) WITHIN GROUP (
            ORDER BY geolocation_lat
        ) AS latitude,
        PERCENTILE_CONT(0.5) WITHIN GROUP (
            ORDER BY geolocation_lng
        ) AS longitude,
        COUNT(*) AS source_points
    FROM valid_geo
    GROUP BY 1, 2
)
SELECT
    c.zip_code_prefix,
    c.state,
    r.city,
    c.latitude,
    c.longitude,
    c.source_points
FROM coordinates c
JOIN ranked_cities r
    ON c.zip_code_prefix = r.zip_code_prefix
    AND c.state = r.state
    AND r.city_rank = 1;

ALTER TABLE gold.dim_geography
ADD PRIMARY KEY (zip_code_prefix, state);

-- 3. CUSTOMER DIMENSION

CREATE TABLE gold.dim_customer AS
SELECT
    c.customer_id,
    c.customer_unique_id,
    c.customer_zip_code_prefix AS zip_code_prefix,
    c.customer_city AS city,
    c.customer_state AS state,
    g.latitude,
    g.longitude
FROM silver.customers c
LEFT JOIN gold.dim_geography g
    ON c.customer_zip_code_prefix = g.zip_code_prefix
    AND c.customer_state = g.state;

ALTER TABLE gold.dim_customer ADD PRIMARY KEY (customer_id);

CREATE INDEX idx_gold_customer_unique
ON gold.dim_customer(customer_unique_id);

-- 4. SELLER DIMENSION

CREATE TABLE gold.dim_seller AS
SELECT
    s.seller_id,
    s.seller_zip_code_prefix AS zip_code_prefix,
    s.seller_city AS city,
    s.seller_state AS state,
    g.latitude,
    g.longitude
FROM silver.sellers s
LEFT JOIN gold.dim_geography g
    ON s.seller_zip_code_prefix = g.zip_code_prefix
    AND s.seller_state = g.state;

ALTER TABLE gold.dim_seller ADD PRIMARY KEY (seller_id);

-- 5. PRODUCT DIMENSION

CREATE TABLE gold.dim_product AS
SELECT
    p.product_id,
    p.product_category_name AS category_original,
    COALESCE(
        t.product_category_name_english,
        p.product_category_name,
        'unknown'
    ) AS category,
    p.product_name_length,
    p.product_description_length,
    p.product_photos_qty,
    p.product_weight_kg,
    p.product_volume_cm3,
    p.product_length_cm,
    p.product_height_cm,
    p.product_width_cm
FROM silver.products p
LEFT JOIN silver.category_translation t
    ON p.product_category_name = t.product_category_name;

ALTER TABLE gold.dim_product ADD PRIMARY KEY (product_id);

CREATE INDEX idx_gold_product_category
ON gold.dim_product(category);

-- 6. ORDER FACT

CREATE TABLE gold.fact_orders AS
WITH item_summary AS (
    SELECT
        order_id,
        COUNT(*) AS item_count,
        COUNT(DISTINCT product_id) AS product_count,
        COUNT(DISTINCT seller_id) AS seller_count,
        SUM(price) AS merchandise_value,
        SUM(freight_value) AS freight_value,
        SUM(item_total_value) AS item_total
    FROM silver.order_items
    GROUP BY order_id
),
payment_summary AS (
    SELECT
        order_id,
        COUNT(*) AS payment_count,
        SUM(payment_value) AS payment_total
    FROM silver.payments
    GROUP BY order_id
),
review_summary AS (
    SELECT
        order_id,
        COUNT(*) AS review_count,
        AVG(review_score)::numeric(8,4) AS avg_review_score
    FROM silver.reviews
    GROUP BY order_id
)
SELECT
    o.order_id,
    o.customer_id,
    d.date_key,
    o.purchase_date,
    o.order_status,
    o.order_purchase_timestamp,
    o.order_approved_at,
    o.order_delivered_carrier_date,
    o.order_delivered_customer_date,
    o.order_estimated_delivery_date,
    COALESCE(i.item_count, 0) AS item_count,
    COALESCE(i.product_count, 0) AS product_count,
    COALESCE(i.seller_count, 0) AS seller_count,
    i.merchandise_value,
    i.freight_value,
    i.item_total,
    p.payment_total,
    COALESCE(p.payment_count, 0) AS payment_count,
    COALESCE(r.review_count, 0) AS review_count,
    r.avg_review_score,
    CASE
        WHEN o.order_status = 'delivered'
        AND o.delivery_days >= 0
        THEN o.delivery_days
    END AS delivery_days,
    CASE
        WHEN o.order_status = 'delivered'
        AND o.delivery_days >= 0
        THEN o.delivery_delay_days
    END AS delivery_delay_days,
    o.delivery_performance,
    CASE
        WHEN o.order_delivered_carrier_date
            >= o.order_purchase_timestamp
        THEN EXTRACT(EPOCH FROM (
            o.order_delivered_carrier_date
            - o.order_purchase_timestamp
        )) / 3600
    END AS purchase_to_carrier_hours,
    CASE
        WHEN i.item_total IS NOT NULL
        AND p.payment_total IS NOT NULL
        THEN p.payment_total - i.item_total
    END AS payment_difference,
    CASE
        WHEN i.item_total IS NULL
            AND p.payment_total IS NULL THEN 'missing_both'
        WHEN i.item_total IS NULL THEN 'missing_items'
        WHEN p.payment_total IS NULL THEN 'missing_payment'
        WHEN ABS(p.payment_total - i.item_total) > 0.01
            THEN 'mismatch'
        ELSE 'matched'
    END AS reconciliation_status,
    o.order_status = 'delivered' AS is_delivered,
    o.order_status = 'canceled' AS is_canceled
FROM silver.orders o
JOIN gold.dim_date d
    ON o.purchase_date = d.full_date
LEFT JOIN item_summary i
    ON o.order_id = i.order_id
LEFT JOIN payment_summary p
    ON o.order_id = p.order_id
LEFT JOIN review_summary r
    ON o.order_id = r.order_id;

ALTER TABLE gold.fact_orders ADD PRIMARY KEY (order_id);

ALTER TABLE gold.fact_orders
ADD FOREIGN KEY (customer_id)
REFERENCES gold.dim_customer(customer_id);

ALTER TABLE gold.fact_orders
ADD FOREIGN KEY (date_key)
REFERENCES gold.dim_date(date_key);

CREATE INDEX idx_gold_orders_date
ON gold.fact_orders(date_key);

CREATE INDEX idx_gold_orders_status
ON gold.fact_orders(order_status);

CREATE INDEX idx_gold_orders_customer
ON gold.fact_orders(customer_id);

-- 7. ORDER ITEM FACT

CREATE TABLE gold.fact_order_items AS
SELECT
    i.order_id,
    i.order_item_id,
    o.customer_id,
    o.date_key,
    i.product_id,
    i.seller_id,
    i.shipping_limit_date,
    i.price AS merchandise_value,
    i.freight_value,
    i.item_total_value,
    i.freight_pct
FROM silver.order_items i
JOIN gold.fact_orders o
    ON i.order_id = o.order_id;

ALTER TABLE gold.fact_order_items
ADD PRIMARY KEY (order_id, order_item_id);

ALTER TABLE gold.fact_order_items
ADD FOREIGN KEY (order_id)
REFERENCES gold.fact_orders(order_id);

ALTER TABLE gold.fact_order_items
ADD FOREIGN KEY (product_id)
REFERENCES gold.dim_product(product_id);

ALTER TABLE gold.fact_order_items
ADD FOREIGN KEY (seller_id)
REFERENCES gold.dim_seller(seller_id);

CREATE INDEX idx_gold_items_product
ON gold.fact_order_items(product_id);

CREATE INDEX idx_gold_items_seller
ON gold.fact_order_items(seller_id);

CREATE INDEX idx_gold_items_date
ON gold.fact_order_items(date_key);

-- 8. PAYMENT FACT

CREATE TABLE gold.fact_payments AS
SELECT
    p.order_id,
    p.payment_sequential,
    o.customer_id,
    o.date_key,
    p.payment_type,
    p.payment_installments,
    p.payment_value
FROM silver.payments p
JOIN gold.fact_orders o
    ON p.order_id = o.order_id;

ALTER TABLE gold.fact_payments
ADD PRIMARY KEY (order_id, payment_sequential);

ALTER TABLE gold.fact_payments
ADD FOREIGN KEY (order_id)
REFERENCES gold.fact_orders(order_id);

CREATE INDEX idx_gold_payments_date
ON gold.fact_payments(date_key);

-- 9. REVIEW FACT

CREATE TABLE gold.fact_reviews AS
SELECT
    r.review_row_id,
    r.review_id,
    r.order_id,
    o.customer_id,
    o.date_key,
    r.review_score,
    r.review_creation_date,
    r.review_answer_timestamp,
    r.has_review_comment,
    r.sentiment_category,
    CASE
        WHEN r.review_answer_timestamp
            >= r.review_creation_date
        THEN EXTRACT(EPOCH FROM (
            r.review_answer_timestamp
            - r.review_creation_date
        )) / 3600
    END AS review_response_hours
FROM silver.reviews r
JOIN gold.fact_orders o
    ON r.order_id = o.order_id;

ALTER TABLE gold.fact_reviews
ADD PRIMARY KEY (review_row_id);

ALTER TABLE gold.fact_reviews
ADD FOREIGN KEY (order_id)
REFERENCES gold.fact_orders(order_id);

CREATE INDEX idx_gold_reviews_order
ON gold.fact_reviews(order_id);

-- ENFORCE SHARED DIMENSION RELATIONSHIPS

ALTER TABLE gold.fact_order_items
ADD FOREIGN KEY (customer_id)
REFERENCES gold.dim_customer(customer_id);

ALTER TABLE gold.fact_order_items
ADD FOREIGN KEY (date_key)
REFERENCES gold.dim_date(date_key);

ALTER TABLE gold.fact_payments
ADD FOREIGN KEY (customer_id)
REFERENCES gold.dim_customer(customer_id);

ALTER TABLE gold.fact_payments
ADD FOREIGN KEY (date_key)
REFERENCES gold.dim_date(date_key);

ALTER TABLE gold.fact_reviews
ADD FOREIGN KEY (customer_id)
REFERENCES gold.dim_customer(customer_id);

ALTER TABLE gold.fact_reviews
ADD FOREIGN KEY (date_key)
REFERENCES gold.dim_date(date_key);

-- OPTIMIZER STATISTICS

ANALYZE gold.dim_date;
ANALYZE gold.dim_geography;
ANALYZE gold.dim_customer;
ANALYZE gold.dim_product;
ANALYZE gold.dim_seller;
ANALYZE gold.fact_orders;
ANALYZE gold.fact_order_items;
ANALYZE gold.fact_payments;
ANALYZE gold.fact_reviews;
