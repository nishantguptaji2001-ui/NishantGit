"""
SQL project: Customer retention cohorts and RFM segmentation (SQLite + Python for charts)

DEMO PROJECT with simulated data. All analysis is done in SQL (CTEs, window functions,
NTILE, date arithmetic). Python only loads the data, runs the queries and draws the charts.

Run:  python cohorts.py
Output: orders.csv, retention.db, queries.sql, dashboard.png, findings.json
"""
import json, sqlite3
from pathlib import Path
import numpy as np, pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = Path(__file__).parent
rng = np.random.default_rng(5)

# ------------------------------------------------------------- simulate customers and orders (2025)
N = 2600
signup_month = rng.choice(12, N, p=np.array([1.3, 1.1, 1, 1, .95, .9, .9, .9, .95, 1, 1.1, 1.2]) / 12.3)
base_ret = rng.uniform(.25, .55, N)          # each customer's monthly purchase propensity
rows = []
for cid in range(N):
    m0 = signup_month[cid]
    for m in range(m0, 12):
        k = m - m0
        p = 1.0 if k == 0 else base_ret[cid] * (0.93 ** k)
        if rng.random() < p:
            for _ in range(1 + (rng.random() < .25)):
                rows.append([100000 + len(rows), f"C{cid+1:05d}", f"2025-{m+1:02d}-{rng.integers(1, 28):02d}", round(float(rng.gamma(2.4, 24)), 2)])
orders = pd.DataFrame(rows, columns=["order_id", "customer_id", "order_date", "amount"])
orders.to_csv(HERE / "orders.csv", index=False)

db = HERE / "retention.db"
db.unlink(missing_ok=True)
con = sqlite3.connect(db)
orders.to_sql("orders", con, index=False)

# ------------------------------------------------------------- SQL
Q = {
"cohort_retention": """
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
GROUP BY i.cohort, i.month_index ORDER BY i.cohort, i.month_index;""",

"rfm": """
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
FROM scored GROUP BY segment ORDER BY revenue DESC;""",

"monthly_new_vs_returning": """
-- New vs returning customers per month using a window function
WITH ranked AS (
  SELECT customer_id, substr(order_date,1,7) AS month,
         ROW_NUMBER() OVER (PARTITION BY customer_id ORDER BY order_date, order_id) AS rn
  FROM orders)
SELECT month, SUM(rn=1) AS new_customers, SUM(rn>1) AS repeat_orders
FROM ranked GROUP BY month ORDER BY month;""",

"top_customers": """
-- Top 5 customers and their share of revenue (running total)
SELECT customer_id, ROUND(SUM(amount),0) AS revenue,
       ROUND(100.0*SUM(SUM(amount)) OVER (ORDER BY SUM(amount) DESC)/(SELECT SUM(amount) FROM orders),1) AS cumulative_share_pct
FROM orders GROUP BY customer_id ORDER BY revenue DESC LIMIT 5;""",
}
(HERE / "queries.sql").write_text("-- SQLite queries for the retention and RFM analysis\n" + "\n".join(f"\n-- ### {k}\n{q.strip()}\n" for k, q in Q.items()))
R = {k: pd.read_sql(q, con) for k, q in Q.items()}
con.close()

# ------------------------------------------------------------- dashboard
BG, PN, TXT, MUT, LN = "#0b1020", "#141b30", "#eef2f8", "#8e9bb3", "#252e4a"
P, C, G, K, Y = "#7c5cff", "#22d3ee", "#34f5a5", "#ff6b9d", "#ffc857"
plt.rcParams.update({"font.family": "Inter", "text.color": TXT})
fig = plt.figure(figsize=(16, 9), facecolor=BG)
fig.text(.04, .945, "Customer Retention Cohorts and RFM (pure SQL)", fontsize=22, fontweight="bold")
fig.text(.04, .91, "Demo project with simulated data · CTEs, window functions, NTILE, date arithmetic in SQLite", fontsize=11, color=MUT)

ret = R["cohort_retention"].pivot(index="cohort", columns="month_index", values="retention_pct")
sizes = R["cohort_retention"].drop_duplicates("cohort").set_index("cohort").cohort_size
ax = fig.add_axes([.10, .08, .50, .76], facecolor=PN)
ax.imshow(ret.values, cmap=plt.matplotlib.colors.LinearSegmentedColormap.from_list("r", ["#141b30", P, C, G]), aspect="auto", vmin=0, vmax=60)
ax.set_xticks(range(ret.shape[1])); ax.set_xticklabels([f"M{i}" for i in ret.columns], color=MUT)
ax.set_yticks(range(len(ret))); ax.set_yticklabels([f"{c}  (n={sizes[c]})" for c in ret.index], color=MUT, fontsize=9)
for i in range(ret.shape[0]):
    for j in range(ret.shape[1]):
        v = ret.values[i, j]
        if not np.isnan(v): ax.text(j, i, f"{v:.0f}", ha="center", va="center", fontsize=8.5, color="#06101F" if v > 35 else TXT)
ax.set_title("Cohort retention: % of signup-month cohort ordering in month k", loc="left", fontsize=12, fontweight="bold", pad=10)
for s in ax.spines.values(): s.set_visible(False)

seg = R["rfm"]
ax = fig.add_axes([.67, .50, .30, .34], facecolor=PN)
cols = {"Champions": G, "Loyal": C, "New / promising": Y, "At risk": K, "Hibernating": "#6c757d"}
ax.barh(seg.segment[::-1], seg.revenue[::-1] / 1e3, color=[cols[s] for s in seg.segment[::-1]], height=.62)
for i, (r, n) in enumerate(zip(seg.revenue[::-1], seg.customers[::-1])): ax.text(r / 1e3 + 1, i, f"${r/1e3:,.0f}K · {n:,} cust.", va="center", fontsize=9, color=TXT)
ax.set_xlim(0, seg.revenue.max() / 1e3 * 1.5); ax.set_title("Revenue by RFM segment", loc="left", fontsize=12, fontweight="bold", pad=10)
for s in ["top", "right"]: ax.spines[s].set_visible(False)
for s in ["left", "bottom"]: ax.spines[s].set_color(LN)
ax.tick_params(colors=MUT)

nv = R["monthly_new_vs_returning"]
ax = fig.add_axes([.67, .08, .30, .33], facecolor=PN)
ax.bar(range(len(nv)), nv.new_customers, color=P, label="New customers", width=.7)
ax.bar(range(len(nv)), nv.repeat_orders, bottom=nv.new_customers, color=C, label="Repeat orders", width=.7)
ax.set_xticks(range(len(nv))); ax.set_xticklabels([m[5:] for m in nv.month], color=MUT, fontsize=8)
ax.legend(frameon=False, labelcolor=TXT, fontsize=9, loc="upper left"); ax.set_title("New vs repeat orders by month", loc="left", fontsize=12, fontweight="bold", pad=10)
for s in ["top", "right"]: ax.spines[s].set_visible(False)
for s in ["left", "bottom"]: ax.spines[s].set_color(LN)
ax.tick_params(colors=MUT)
fig.savefig(HERE / "dashboard.png", dpi=110, facecolor=BG)

m1 = ret[1].mean(); m3 = ret[3].mean() if 3 in ret.columns else float("nan")
top = R["top_customers"]
F = [f"{orders.customer_id.nunique():,} customers placed {len(orders):,} orders worth ${orders.amount.sum()/1e3:,.0f}K in 2025.",
     f"On average {m1:.0f}% of a cohort orders again in month 1, falling to {m3:.0f}% by month 3.",
     f"Champions are {seg.set_index('segment').customers['Champions']/seg.customers.sum():.0%} of customers and {seg.set_index('segment').revenue['Champions']/seg.revenue.sum():.0%} of revenue.",
     f"The top 5 customers account for {top.cumulative_share_pct.iloc[-1]}% of revenue, so there is no heavy concentration risk."]
(HERE / "findings.json").write_text(json.dumps(F))
print("\n".join(F))
