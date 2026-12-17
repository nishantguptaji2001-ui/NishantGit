"""
Project 1: Sales Performance Dashboard (SQL + Python)

DEMO PROJECT. The data is simulated (random but realistic) so the project
can be shared publicly. All numbers on the dashboard come from the SQL
queries in this script.

Run:  python sales_dashboard.py
Output: sales_data.csv, sales.db, queries.sql, dashboard.png
"""
import sqlite3
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from pathlib import Path

HERE = Path(__file__).parent
rng = np.random.default_rng(42)

# ---------------------------------------------------------------- 1. data
N = 6000
regions = ["North", "South", "East", "West"]
region_w = [0.22, 0.18, 0.33, 0.27]
categories = {            # category: (avg price, price spread)
    "Electronics": (320, 120),
    "Furniture":   (210, 80),
    "Clothing":    (55, 20),
    "Home & Kitchen": (75, 30),
    "Sports":      (90, 35),
}
cat_names = list(categories)
cat_w = [0.18, 0.12, 0.30, 0.24, 0.16]

# more orders later in the year + a November/December peak
days = pd.date_range("2025-01-01", "2025-12-31")
season = np.ones(len(days))
season *= np.linspace(0.8, 1.25, len(days))                  # growth through the year
season[(days.month == 11) | (days.month == 12)] *= 1.45      # holiday peak
season[(days.month == 2)] *= 0.9
season /= season.sum()
order_dates = rng.choice(days, size=N, p=season)

cat = rng.choice(cat_names, size=N, p=cat_w)
price = np.array([max(5, rng.normal(*categories[c])) for c in cat]).round(2)
df = pd.DataFrame({
    "order_id": np.arange(10001, 10001 + N),
    "order_date": pd.to_datetime(order_dates).strftime("%Y-%m-%d"),
    "customer_id": rng.integers(1, 2200, N),
    "region": rng.choice(regions, size=N, p=region_w),
    "category": cat,
    "units": rng.choice([1, 1, 1, 2, 2, 3, 4], size=N),
    "unit_price": price,
    "discount_pct": rng.choice([0, 0, 0, 5, 10, 15, 20], size=N),
}).sort_values("order_date").reset_index(drop=True)
df.to_csv(HERE / "sales_data.csv", index=False)

# ---------------------------------------------------------------- 2. SQL
db = HERE / "sales.db"
if db.exists():
    db.unlink()
con = sqlite3.connect(db)
df.to_sql("orders", con, index=False)

QUERIES = {
"kpis": """
SELECT ROUND(SUM(units*unit_price*(1-discount_pct/100.0)),2) AS revenue,
       COUNT(*)                                                AS orders,
       ROUND(AVG(units*unit_price*(1-discount_pct/100.0)),2)   AS avg_order_value,
       COUNT(DISTINCT customer_id)                             AS customers
FROM orders;""",

"monthly": """
WITH m AS (
  SELECT substr(order_date,1,7) AS month,
         SUM(units*unit_price*(1-discount_pct/100.0)) AS revenue
  FROM orders GROUP BY month)
SELECT month, ROUND(revenue,2) AS revenue,
       ROUND(100.0*(revenue - LAG(revenue) OVER (ORDER BY month))
             / LAG(revenue) OVER (ORDER BY month),1) AS mom_growth_pct
FROM m ORDER BY month;""",

"by_category": """
SELECT category,
       ROUND(SUM(units*unit_price*(1-discount_pct/100.0)),2) AS revenue,
       ROUND(100.0*SUM(units*unit_price*(1-discount_pct/100.0))
             / (SELECT SUM(units*unit_price*(1-discount_pct/100.0)) FROM orders),1) AS share_pct
FROM orders GROUP BY category ORDER BY revenue DESC;""",

"by_region": """
SELECT region,
       ROUND(SUM(units*unit_price*(1-discount_pct/100.0)),2) AS revenue,
       COUNT(*) AS orders
FROM orders GROUP BY region ORDER BY revenue DESC;""",

"discount_impact": """
SELECT CASE WHEN discount_pct=0 THEN 'No discount'
            WHEN discount_pct<=10 THEN '5-10%' ELSE '15-20%' END AS discount_band,
       COUNT(*) AS orders,
       ROUND(AVG(units),2) AS avg_units_per_order
FROM orders GROUP BY discount_band ORDER BY MIN(discount_pct);""",

"repeat_customers": """
SELECT ROUND(100.0*SUM(CASE WHEN n>1 THEN 1 ELSE 0 END)/COUNT(*),1) AS repeat_customer_pct
FROM (SELECT customer_id, COUNT(*) AS n FROM orders GROUP BY customer_id);""",
}

(HERE / "queries.sql").write_text(
    "-- Queries used for the dashboard (SQLite dialect)\n" +
    "\n".join(f"\n-- {k}\n{q.strip()}\n" for k, q in QUERIES.items()))

R = {k: pd.read_sql(q, con) for k, q in QUERIES.items()}
con.close()
for k, v in R.items():
    print(f"\n== {k} ==\n{v.to_string(index=False)}")

# ---------------------------------------------------------------- 3. dashboard
BG, CARD, TXT, MUT = "#0b1020", "#141b30", "#eef2f8", "#8e9bb3"
P, C, G, K = "#7c5cff", "#22d3ee", "#34f5a5", "#ff6b9d"
plt.rcParams.update({"font.family": "Inter", "text.color": TXT,
                     "axes.labelcolor": MUT, "xtick.color": MUT, "ytick.color": MUT})

fig = plt.figure(figsize=(16, 9), facecolor=BG)
gs = fig.add_gridspec(3, 4, height_ratios=[0.55, 1.6, 1.6], hspace=0.45, wspace=0.3,
                      left=0.1, right=0.97, top=0.88, bottom=0.07)
fig.text(0.04, 0.945, "Sales Performance Dashboard · 2025", fontsize=22, fontweight="bold")
fig.text(0.04, 0.905, "Demo project with simulated data · built with SQL (SQLite) + Python",
         fontsize=11, color=MUT)

k = R["kpis"].iloc[0]
m = R["monthly"]
cards = [("Total revenue", f"${k.revenue/1e6:,.2f}M"),
         ("Orders", f"{int(k.orders):,}"),
         ("Avg order value", f"${k.avg_order_value:,.0f}"),
         ("Repeat customers", f"{R['repeat_customers'].iloc[0,0]:.0f}%")]
for i, (lbl, val) in enumerate(cards):
    ax = fig.add_subplot(gs[0, i]); ax.set_facecolor(CARD); ax.set_xticks([]); ax.set_yticks([])
    for s in ax.spines.values(): s.set_color("#252e4a")
    ax.text(0.06, 0.66, lbl, color=MUT, fontsize=11, transform=ax.transAxes)
    ax.text(0.06, 0.2, val, fontsize=24, fontweight="bold", transform=ax.transAxes,
            color=[C, P, G, K][i])

def panel(ax, title):
    ax.set_facecolor(CARD)
    for s in ["top", "right"]: ax.spines[s].set_visible(False)
    for s in ["left", "bottom"]: ax.spines[s].set_color("#252e4a")
    ax.set_title(title, loc="left", fontsize=12, fontweight="bold", pad=10)
    ax.grid(axis="y", color="#252e4a", lw=.6); ax.set_axisbelow(True)

ax = fig.add_subplot(gs[1, :3]); panel(ax, "Monthly revenue")
lbl = pd.to_datetime(m.month).dt.strftime("%b")
ax.fill_between(range(12), m.revenue/1000, color=P, alpha=.18)
ax.plot(range(12), m.revenue/1000, color=C, lw=3, marker="o", ms=6)
ax.set_xticks(range(12)); ax.set_xticklabels(lbl); ax.set_ylabel("$ thousands"); ax.set_ylim(0, m.revenue.max()/1000*1.2)
pk = m.revenue.idxmax()
ax.annotate(f"Peak: {lbl[pk]}  ${m.revenue[pk]/1000:,.0f}k", (pk, m.revenue[pk]/1000),
            xytext=(pk-4.2, m.revenue[pk]/1000*1.08), color=G, fontsize=11,
            arrowprops=dict(arrowstyle="->", color=G))

ax = fig.add_subplot(gs[1, 3]); ax.set_facecolor(CARD)
ax.set_xticks([]); ax.set_yticks([])
for s in ax.spines.values(): s.set_color("#252e4a")
ax.set_title("Month-over-month growth", loc="left", fontsize=12, fontweight="bold", pad=10)
mm = m.dropna().tail(5)
for i, (mo, g) in enumerate(zip(mm.month, mm.mom_growth_pct)):
    y = 0.85 - i*0.19
    ax.text(0.06, y, pd.to_datetime(mo).strftime("%b"), color=MUT, fontsize=11, transform=ax.transAxes)
    ax.text(0.94, y, f"{g:+.1f}%", ha="right", fontsize=13, fontweight="bold",
            color=G if g >= 0 else K, transform=ax.transAxes)

ax = fig.add_subplot(gs[2, :2]); panel(ax, "Revenue by category")
c = R["by_category"].iloc[::-1]
b = ax.barh(c.category, c.revenue/1000, color=[P, C, G, K, "#ffc857"][:len(c)][::-1] if False else P)
for r_, s in zip(b, c.share_pct):
    ax.text(r_.get_width()+8, r_.get_y()+r_.get_height()/2, f"{s}%", va="center", color=TXT, fontsize=10)
ax.set_xlabel("$ thousands"); ax.grid(axis="x", color="#252e4a", lw=.6); ax.grid(axis="y", visible=False)
ax.set_xlim(0, c.revenue.max()/1000*1.15)

ax = fig.add_subplot(gs[2, 2:]); panel(ax, "Revenue by region")
r = R["by_region"]
ax.bar(r.region, r.revenue/1000, color=[C, P, G, K], width=.55)
for i, (v, o) in enumerate(zip(r.revenue, r.orders)):
    ax.text(i, v/1000+10, f"${v/1000:,.0f}k\n{o:,} orders", ha="center", fontsize=10, color=TXT)
ax.set_ylabel("$ thousands"); ax.set_ylim(0, r.revenue.max()/1000*1.25)

fig.savefig(HERE / "dashboard.png", dpi=130, facecolor=BG)
print("\nSaved dashboard.png")
