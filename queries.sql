-- Queries used for the dashboard (SQLite dialect)

-- kpis
SELECT ROUND(SUM(units*unit_price*(1-discount_pct/100.0)),2) AS revenue,
       COUNT(*)                                                AS orders,
       ROUND(AVG(units*unit_price*(1-discount_pct/100.0)),2)   AS avg_order_value,
       COUNT(DISTINCT customer_id)                             AS customers
FROM orders;


-- monthly
WITH m AS (
  SELECT substr(order_date,1,7) AS month,
         SUM(units*unit_price*(1-discount_pct/100.0)) AS revenue
  FROM orders GROUP BY month)
SELECT month, ROUND(revenue,2) AS revenue,
       ROUND(100.0*(revenue - LAG(revenue) OVER (ORDER BY month))
             / LAG(revenue) OVER (ORDER BY month),1) AS mom_growth_pct
FROM m ORDER BY month;


-- by_category
SELECT category,
       ROUND(SUM(units*unit_price*(1-discount_pct/100.0)),2) AS revenue,
       ROUND(100.0*SUM(units*unit_price*(1-discount_pct/100.0))
             / (SELECT SUM(units*unit_price*(1-discount_pct/100.0)) FROM orders),1) AS share_pct
FROM orders GROUP BY category ORDER BY revenue DESC;


-- by_region
SELECT region,
       ROUND(SUM(units*unit_price*(1-discount_pct/100.0)),2) AS revenue,
       COUNT(*) AS orders
FROM orders GROUP BY region ORDER BY revenue DESC;


-- discount_impact
SELECT CASE WHEN discount_pct=0 THEN 'No discount'
            WHEN discount_pct<=10 THEN '5-10%' ELSE '15-20%' END AS discount_band,
       COUNT(*) AS orders,
       ROUND(AVG(units),2) AS avg_units_per_order
FROM orders GROUP BY discount_band ORDER BY MIN(discount_pct);


-- repeat_customers
SELECT ROUND(100.0*SUM(CASE WHEN n>1 THEN 1 ELSE 0 END)/COUNT(*),1) AS repeat_customer_pct
FROM (SELECT customer_id, COUNT(*) AS n FROM orders GROUP BY customer_id);
