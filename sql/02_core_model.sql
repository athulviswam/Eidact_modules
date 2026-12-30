-- Step 3: the core model (the ontology).
-- One clean table per business object, all keyed the same way:
-- store_code, sku_code, supplier_code and date.

CREATE SCHEMA IF NOT EXISTS core;

CREATE OR REPLACE TABLE core.store AS SELECT * FROM staging.store;
CREATE OR REPLACE TABLE core.product AS SELECT * FROM staging.product;

CREATE OR REPLACE TABLE core.calendar AS
SELECT d::DATE AS date, date_trunc('week', d)::DATE AS week_start, dayofweek(d) AS weekday,
       dayofweek(d) IN (0, 6) AS is_weekend
FROM generate_series((SELECT min(date) FROM staging.sales), (SELECT max(date) FROM staging.sales), INTERVAL 1 DAY) t(d);

-- Deliveries, with how late and how short each one was.
CREATE OR REPLACE TABLE core.delivery AS
SELECT d.po_number, upper(d.supplier_code) AS supplier_code, d.order_date, d.promised_date, d.received_date,
       d.qty_ordered, d.qty_received,
       datediff('day', d.order_date, d.received_date) AS lead_days,
       d.received_date <= d.promised_date AS on_time,
       d.qty_received >= 0.95 * d.qty_ordered AS in_full
FROM raw.deliveries d
WHERE d.received_date IS NOT NULL;

-- Suppliers, with their real record next to their promise.
CREATE OR REPLACE TABLE core.supplier AS
SELECT s.*,
       round(avg(d.lead_days), 1) AS real_lead_days,
       avg(d.on_time::INT) AS on_time_rate,
       avg(d.in_full::INT) AS in_full_rate,
       count(d.po_number) AS deliveries_13w
FROM staging.supplier s
LEFT JOIN core.delivery d USING (supplier_code)
GROUP BY ALL;

CREATE OR REPLACE TABLE core.open_order AS
SELECT po_number, upper(supplier_code) AS supplier_code, upper(store_code) AS store_code,
       upper(sku_code) AS sku_code, qty, order_date, expected_date
FROM raw.open_orders;

CREATE OR REPLACE TABLE core.sales_daily AS SELECT * FROM staging.sales;

-- The daily grid: every store x product x day, with sales, stock and the
-- stockout correction. A day with no stock and no sales is not a day with no
-- demand, so corrected_units replaces it with the average of nearby in-stock days.
CREATE OR REPLACE TABLE core.stock_daily AS
WITH grid AS (
    SELECT st.store_code, p.sku_code, c.date
    FROM core.store st CROSS JOIN core.product p CROSS JOIN core.calendar c
), joined AS (
    SELECT g.*, coalesce(s.units, 0) AS units, coalesce(s.net_sales, 0) AS net_sales, k.closing_stock
    FROM grid g
    LEFT JOIN core.sales_daily s USING (store_code, sku_code, date)
    LEFT JOIN staging.stock k USING (store_code, sku_code, date)
), filled AS (
    -- a missing stock row is estimated from the day before, less that day's sales
    SELECT *,
           closing_stock IS NULL AS stock_estimated,
           coalesce(closing_stock,
                    greatest(lag(closing_stock) OVER w - units, 0)) AS on_hand
    FROM joined
    WINDOW w AS (PARTITION BY store_code, sku_code ORDER BY date)
)
SELECT store_code, sku_code, date, units, net_sales, on_hand, stock_estimated,
       (on_hand > 0 OR units > 0) AS in_stock,
       CASE WHEN on_hand > 0 OR units > 0 THEN units
            ELSE coalesce(avg(CASE WHEN on_hand > 0 OR units > 0 THEN units END)
                          OVER (PARTITION BY store_code, sku_code ORDER BY date
                                ROWS BETWEEN 28 PRECEDING AND 28 FOLLOWING), 0)
       END AS corrected_units
FROM filled;
