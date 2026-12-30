-- Step 2: clean and match.
-- Turns the raw tables into tidy staging tables, and records anything that
-- does not match the master lists (a sale for a store or product we don't know).

CREATE SCHEMA IF NOT EXISTS staging;

CREATE OR REPLACE TABLE staging.store AS
SELECT DISTINCT upper(store_code) AS store_code, store_name, region, coalesce(cluster, region) AS cluster, state,
       TRY_CAST(opens AS INTEGER) AS opens, TRY_CAST(closes AS INTEGER) AS closes
FROM raw.stores;

CREATE OR REPLACE TABLE staging.product AS
SELECT upper(sku_code) AS sku_code, product_name, category, coalesce(nullif(trim(CAST(department AS VARCHAR)), ''), category) AS department,
       upper(supplier_code) AS supplier_code,
       unit_cost, price, coalesce(case_size, 1) AS case_size, shelf_life_days, barcode
FROM raw.products;

CREATE OR REPLACE TABLE staging.supplier AS
SELECT upper(supplier_code) AS supplier_code, supplier_name, promised_lead_days, coalesce(min_order_value, 0) AS min_order_value
FROM raw.suppliers;

-- Sales and stock: keep only rows whose store and product are in the master lists.
CREATE OR REPLACE TABLE staging.sales AS
SELECT s.date, upper(s.store_code) AS store_code, upper(s.sku_code) AS sku_code,
       sum(s.units)::BIGINT AS units, sum(coalesce(s.net_sales, s.units * p.price))::DOUBLE AS net_sales
FROM raw.sales s
JOIN staging.store st ON st.store_code = upper(s.store_code)
JOIN staging.product p ON p.sku_code = upper(s.sku_code)
GROUP BY ALL;

CREATE OR REPLACE TABLE staging.stock AS
SELECT s.date, upper(s.store_code) AS store_code, upper(s.sku_code) AS sku_code, s.closing_stock::BIGINT AS closing_stock
FROM raw.stock s
JOIN staging.store st ON st.store_code = upper(s.store_code)
JOIN staging.product p ON p.sku_code = upper(s.sku_code);

INSERT INTO meta.issues
SELECT (SELECT max(load_id) FROM meta.loads), 'warning', 'sales.xlsx', 'unknown_reference',
       count(*) || ' sales rows name a store or product that is not in the master lists', count(*),
       'Held aside until the store or product is added'
FROM raw.sales s
WHERE upper(s.store_code) NOT IN (SELECT store_code FROM staging.store)
   OR upper(s.sku_code) NOT IN (SELECT sku_code FROM staging.product)
HAVING count(*) > 0;
