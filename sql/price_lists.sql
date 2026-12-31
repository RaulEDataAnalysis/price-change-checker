-- Builds the two price lists from public Iowa liquor sales data.
-- Each item keeps the price on its last sale date in the month.
-- The March rows are data/old_prices.csv. The April rows are data/new_prices.csv.
WITH prices AS (
  SELECT
    DATE_TRUNC(date, MONTH) AS month, item_number, date AS last_sold,
    item_description, category_name, vendor_name, pack, bottle_volume_ml,
    state_bottle_cost AS cost, state_bottle_retail AS retail,
    COUNT(*) AS line_count
  FROM `bigquery-public-data.iowa_liquor_sales.sales`
  WHERE date BETWEEN '2026-03-01' AND '2026-04-30'
  GROUP BY ALL
)
SELECT * EXCEPT (line_count)
FROM prices
QUALIFY ROW_NUMBER() OVER (
  PARTITION BY month, item_number
  ORDER BY last_sold DESC, line_count DESC, retail DESC, item_description, cost
) = 1
ORDER BY month, item_number;
