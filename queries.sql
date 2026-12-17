-- SQLite queries for the retention and RFM analysis

-- ### cohort_retention
-- Share of each signup-month cohort that ordered again k months later
WITH first_order AS (
  SELECT customer_id, MIN(substr(order_date,1,7)) AS cohort FROM orders GROUP BY customer_id),
activity AS (
  SELECT DISTINCT o.customer_id, f.cohort, substr(o.order_date,1,7) AS active_month
  FROM orders o JOIN first_order f USING (customer_id)),
indexed AS (
  SELECT cohort, customer_id,
         (CAST(substr(active_month,1,4) AS INT)-CAST(substr(cohort,1,4) AS INT))*12
         + CAST(substr(active_month,6,2) AS INT)-CAST(substr(cohort,6,2) AS INT) AS month_index
  FROM activity),
size AS (SELECT cohort, COUNT(*) AS n FROM first_order GROUP BY cohort)
SELECT i.cohort, s.n AS cohort_size, i.month_index,
       ROUND(100.0*COUNT(DISTINCT i.customer_id)/s.n,1) AS retention_pct
FROM indexed i JOIN size s USING (cohort)
GROUP BY i.cohort, i.month_index ORDER BY i.cohort, i.month_index;


-- ### rfm
-- RFM scores with NTILE(5) and a segment label
WITH base AS (
  SELECT customer_id,
         CAST(julianday('2025-12-31') - julianday(MAX(order_date)) AS INT) AS recency_days,
         COUNT(*) AS frequency, ROUND(SUM(amount),2) AS monetary
  FROM orders GROUP BY customer_id),
scored AS (
  SELECT *, 6 - NTILE(5) OVER (ORDER BY recency_days) AS r,
            NTILE(5) OVER (ORDER BY frequency) AS f,
            NTILE(5) OVER (ORDER BY monetary)  AS m
  FROM base)
SELECT CASE WHEN r>=4 AND f>=4 THEN 'Champions'
            WHEN r>=3 AND f>=3 THEN 'Loyal'
            WHEN r>=4 AND f<=2 THEN 'New / promising'
            WHEN r<=2 AND f>=3 THEN 'At risk'
            ELSE 'Hibernating' END AS segment,
       COUNT(*) AS customers, ROUND(SUM(monetary),0) AS revenue,
       ROUND(AVG(monetary),0) AS avg_value
FROM scored GROUP BY segment ORDER BY revenue DESC;


-- ### monthly_new_vs_returning
-- New vs returning customers per month using a window function
WITH ranked AS (
  SELECT customer_id, substr(order_date,1,7) AS month,
         ROW_NUMBER() OVER (PARTITION BY customer_id ORDER BY order_date, order_id) AS rn
  FROM orders)
SELECT month, SUM(rn=1) AS new_customers, SUM(rn>1) AS repeat_orders
FROM ranked GROUP BY month ORDER BY month;


-- ### top_customers
-- Top 5 customers and their share of revenue (running total)
SELECT customer_id, ROUND(SUM(amount),0) AS revenue,
       ROUND(100.0*SUM(SUM(amount)) OVER (ORDER BY SUM(amount) DESC)/(SELECT SUM(amount) FROM orders),1) AS cumulative_share_pct
FROM orders GROUP BY customer_id ORDER BY revenue DESC LIMIT 5;
