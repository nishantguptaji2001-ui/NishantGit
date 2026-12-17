"""
End-to-end project 1: Retail sales pipeline.  SQL (extract) > Python (clean + analyse) > Excel (report) > Power BI (dashboard)

DEMO PROJECT with simulated data. It follows the same path a real engagement takes:
  1. A source database (SQLite stands in for the company's SQL database) is created with realistic problems.
  2. SQL extracts a flat order-level table (queries.sql).
  3. Python reconciles, cleans, validates and analyses it.
  4. An Excel report is produced with live formulas, charts and a data-quality log.
  5. A star schema (CSV) and DAX measures are exported for Power BI, and a dashboard design preview is drawn.

Run:  python pipeline.py
Output: source.db, queries.sql, clean_orders.csv, Retail_Sales_Report.xlsx, powerbi/*.csv, powerbi/measures.dax,
        dashboard.png, findings.json
"""
import json, sqlite3
from pathlib import Path
import numpy as np, pandas as pd
from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.formatting.rule import DataBarRule
from openpyxl.styles import Alignment, Font, PatternFill
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch

HERE = Path(__file__).parent
(HERE / "powerbi").mkdir(exist_ok=True)
rng = np.random.default_rng(31)
stats = {}

# =============================================================== 1. source database (with realistic mess)
stores = pd.DataFrame({"store_id": range(1, 9), "store_name": ["Downtown", "Riverside", "Airport", "Uptown", "Harbor", "Westgate", "Old Town", "Lakeside"],
                       "region": ["East", "East", "West", "North", "South", "West", "North", "South"]})
cats = {"Electronics": (310, .22), "Home": (85, .38), "Beauty": (32, .55), "Sports": (70, .35), "Grocery": (11, .24)}
prods = pd.DataFrame([[i + 1, f"{c} item {j+1}", c, round(cats[c][0] * rng.uniform(.5, 1.6), 2)] for i, (c, j) in enumerate((c, j) for c in cats for j in range(8))],
                     columns=["product_id", "product_name", "category", "unit_price"])
prods["unit_cost"] = (prods.unit_price * (1 - prods.category.map({c: v[1] for c, v in cats.items()})) * rng.uniform(.95, 1.05, len(prods))).round(2)
city_variants = {"New York": ["New York", "new york", "NYC", "New York "], "Chicago": ["Chicago", "chicago", "CHI"], "Austin": ["Austin", "austin "], "Seattle": ["Seattle", "SEATTLE"]}
cust = pd.DataFrame({"customer_id": range(1, 3001), "city": [rng.choice(city_variants[c]) for c in rng.choice(list(city_variants), 3000, p=[.4, .25, .2, .15])],
                     "signup_date": (pd.Timestamp("2023-01-01") + pd.to_timedelta(rng.integers(0, 1100, 3000), unit="D")).strftime("%Y-%m-%d")})
n_orders = 12000
w = np.array([.8, .8, .9, .9, 1, 1, 1, 1.05, 1.1, 1.2, 1.5, 1.7]); w /= w.sum()
mo = rng.choice(12, n_orders, p=w) + 1
orders = pd.DataFrame({"order_id": range(50001, 50001 + n_orders),
                       "order_date": [f"2025-{m:02d}-{rng.integers(1, 28):02d}" for m in mo],
                       "customer_id": rng.choice(np.r_[cust.customer_id.values, [np.nan] * 120], n_orders),
                       "store_id": rng.choice(stores.store_id, n_orders, p=[.2, .16, .14, .12, .1, .1, .1, .08])})
pw = prods.category.map({"Electronics": .5, "Home": 1, "Beauty": 1.2, "Sports": .8, "Grocery": 2}).pipe(lambda s_: s_ / s_.sum()).values
items, line = [], 1
for oid in orders.order_id:
    k = int(rng.choice([1, 2, 3, 4], p=[.45, .3, .17, .08]))
    for pid in rng.choice(prods.product_id, size=k, replace=False, p=pw):
        items.append([line, oid, int(pid), int(rng.choice([1, 1, 1, 2, 3]))]); line += 1
items = pd.DataFrame(items, columns=["line_id", "order_id", "product_id", "quantity"])
items = pd.concat([items, items.sample(260, random_state=2)], ignore_index=True)       # accidental duplicates
src = HERE / "source.db"; src.unlink(missing_ok=True)
con = sqlite3.connect(src)
for name, d in [("stores", stores), ("products", prods), ("customers", cust), ("orders", orders), ("order_items", items)]:
    d.to_sql(name, con, index=False)

# =============================================================== 2. SQL extract
EXTRACT = """
SELECT i.line_id, o.order_id, o.order_date, o.customer_id, c.city AS customer_city,
       s.store_id, s.store_name, s.region,
       p.product_id, p.category, i.quantity, p.unit_price, p.unit_cost
FROM order_items i
JOIN orders   o ON o.order_id   = i.order_id
JOIN products p ON p.product_id = i.product_id
JOIN stores   s ON s.store_id   = o.store_id
LEFT JOIN customers c ON c.customer_id = o.customer_id;"""
CHECKS = """
-- reconciliation checks run on the source before extracting
SELECT COUNT(*) AS order_lines FROM order_items;
SELECT COUNT(*) AS duplicate_lines FROM (SELECT line_id, COUNT(*) n FROM order_items GROUP BY line_id HAVING n>1);
SELECT COUNT(*) AS orders_without_customer FROM orders WHERE customer_id IS NULL;"""
(HERE / "queries.sql").write_text("-- Extract used by the pipeline\n" + EXTRACT.strip() + "\n" + CHECKS)
raw = pd.read_sql(EXTRACT, con)
stats["raw_rows"] = len(raw)
stats["src_orders"] = int(pd.read_sql("SELECT COUNT(*) n FROM orders", con).n[0])
con.close()

# =============================================================== 3. clean + validate
df = raw.copy()
dups = int(df.duplicated(subset=["line_id"]).sum())
df = df.drop_duplicates(subset=["line_id"]).copy()          # the same order line loaded twice
stats["duplicates_removed"] = dups
city_map = {v.strip().lower(): k for k, vs in city_variants.items() for v in vs} | {"nyc": "New York", "chi": "Chicago"}
fixed_city = int((~cust.city.isin(city_variants.keys())).sum())
df["customer_city"] = df.customer_city.str.strip().str.lower().map(city_map)
stats["city_fixed"] = fixed_city
guest = int(df.customer_id.isna().sum())
df["customer_id"] = df.customer_id.fillna(0).astype(int)          # 0 = guest checkout
df["customer_city"] = df.customer_city.fillna("Guest / unknown")
stats["guest_lines"] = guest
df["order_date"] = pd.to_datetime(df.order_date)
df["month"] = df.order_date.dt.strftime("%Y-%m")
df["revenue"] = (df.quantity * df.unit_price).round(2)
df["cost"] = (df.quantity * df.unit_cost).round(2)
df["profit"] = df.revenue - df.cost
assert (df.revenue > 0).all() and df.order_id.nunique() == stats["src_orders"], "reconciliation failed"
stats["clean_rows"] = len(df)
df.to_csv(HERE / "clean_orders.csv", index=False)

order_lvl = df.groupby(["order_id", "order_date", "month", "store_name", "region", "customer_id"], as_index=False).agg(revenue=("revenue", "sum"), cost=("cost", "sum"), units=("quantity", "sum"))
order_lvl["order_date"] = order_lvl.order_date.dt.date

# =============================================================== 4. analysis
R, P = df.revenue.sum(), df.profit.sum()
orders_n = df.order_id.nunique()
by_month = df.groupby("month").agg(revenue=("revenue", "sum"), profit=("profit", "sum"))
by_store = df.groupby("store_name").agg(revenue=("revenue", "sum"), profit=("profit", "sum")).sort_values("revenue", ascending=False)
by_cat = df.groupby("category").agg(revenue=("revenue", "sum"), profit=("profit", "sum")); by_cat["margin"] = by_cat.profit / by_cat.revenue
rep = df[df.customer_id > 0].groupby("customer_id").order_id.nunique(); repeat = (rep > 1).mean()

# =============================================================== 5. Excel report
wb = Workbook(); ws = wb.active; ws.title = "Summary"; ws.sheet_view.showGridLines = False
wd = wb.create_sheet("Orders"); wl = wb.create_sheet("Pipeline log")
wd.append(["OrderID", "Date", "Month", "Store", "Region", "CustomerID", "Revenue", "Cost", "Units"])
for r in order_lvl[["order_id", "order_date", "month", "store_name", "region", "customer_id", "revenue", "cost", "units"]].itertuples(index=False): wd.append(list(r))
for c in wd[1]: c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="1B2540")
for row in wd.iter_rows(min_row=2):
    row[1].number_format = "dd-mmm-yyyy"; row[6].number_format = row[7].number_format = '"$"#,##0.00'
wd.freeze_panes = "A2"; wd.auto_filter.ref = wd.dimensions
N = wd.max_row
rg = lambda col: f"Orders!${col}$2:${col}${N}"
ws["B2"] = "Retail Sales Report · 2025"; ws["B2"].font = Font(bold=True, size=20, color="1B2540")
ws["B3"] = "Demo project · simulated data · produced by the SQL > Python > Excel > Power BI pipeline"; ws["B3"].font = Font(italic=True, color="6B7592")
for i, (lbl, f, fmt, col) in enumerate([("Revenue", f"=SUM({rg('G')})", '"$"#,##0', "7C5CFF"), ("Profit", f"=SUM({rg('G')})-SUM({rg('H')})", '"$"#,##0', "20BF6B"),
                                        ("Orders", f"=COUNTA({rg('A')})", "#,##0", "22A6B3"), ("Avg order value", f"=SUM({rg('G')})/COUNTA({rg('A')})", '"$"#,##0.00', "EB3B5A")]):
    c = 2 + i * 3
    for r in (5, 6):
        ws.merge_cells(start_row=r, start_column=c, end_row=r, end_column=c + 1)
        for cc in (c, c + 1): ws.cell(r, cc).fill = PatternFill("solid", fgColor="EEF0FB")
    ws.cell(5, c, lbl).font = Font(color="6B7592", size=10); x = ws.cell(6, c, f); x.font = Font(bold=True, size=20, color=col); x.number_format = fmt
    ws.cell(5, c).alignment = x.alignment = Alignment(indent=1)
ws.row_dimensions[6].height = 34
def tbl(top, title, head, rows, fmts):
    ws.cell(top, 2, title).font = Font(bold=True, size=12, color="1B2540")
    for j, h in enumerate(head):
        c = ws.cell(top + 1, 2 + j, h); c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="1B2540")
    for i, r in enumerate(rows):
        for j, v in enumerate(r):
            c = ws.cell(top + 2 + i, 2 + j, v)
            if fmts[j]: c.number_format = fmts[j]
    return top + 2, top + 1 + len(rows)
months = list(by_month.index); st = list(by_store.index)
m1, m2 = tbl(9, "Monthly revenue", ["Month", "Revenue", "Profit"], [[m, f'=SUMIFS({rg("G")},{rg("C")},B{11+i})', f'=C{11+i}-SUMIFS({rg("H")},{rg("C")},B{11+i})'] for i, m in enumerate(months)], [None, '"$"#,##0', '"$"#,##0'])
s1, s2 = tbl(25, "Revenue by store", ["Store", "Revenue", "Profit"], [[s, f'=SUMIFS({rg("G")},{rg("D")},B{27+i})', f'=C{27+i}-SUMIFS({rg("H")},{rg("D")},B{27+i})'] for i, s in enumerate(st)], [None, '"$"#,##0', '"$"#,##0'])
c1, c2 = tbl(37, "Category margin (from cleaned line items)", ["Category", "Revenue", "Margin %"], [[c, float(by_cat.revenue[c]), float(by_cat.margin[c])] for c in by_cat.index], [None, '"$"#,##0', "0.0%"])
for a, b in ((s1, s2),): ws.conditional_formatting.add(f"C{a}:C{b}", DataBarRule(start_type="num", start_value=0, end_type="max", color="7C5CFF"))
ln = LineChart(); ln.title = "Monthly revenue and profit"; ln.height, ln.width = 7.4, 15.5
ln.add_data(Reference(ws, min_col=3, min_row=m1 - 1, max_row=m2, max_col=4), titles_from_data=True); ln.set_categories(Reference(ws, min_col=2, min_row=m1, max_row=m2))
ln.series[0].graphicalProperties.line.solidFill = "7C5CFF"; ln.series[1].graphicalProperties.line.solidFill = "22D3EE"; ln.legend.position = "b"; ws.add_chart(ln, "G8")
bc = BarChart(); bc.type = "bar"; bc.title = "Revenue by store"; bc.height, bc.width = 7.4, 15.5; bc.legend = None
bc.add_data(Reference(ws, min_col=3, min_row=s1 - 1, max_row=s2), titles_from_data=True); bc.set_categories(Reference(ws, min_col=2, min_row=s1, max_row=s2)); bc.series[0].graphicalProperties.solidFill = "22D3EE"; ws.add_chart(bc, "G23")
ws.column_dimensions["A"].width = 3
for col in "BCDEFGHIJKLM": ws.column_dimensions[col].width = 15
ws.column_dimensions["B"].width = 22
ws.page_setup.orientation = "landscape"; ws.page_setup.fitToWidth = 1; ws.page_setup.fitToHeight = 1; ws.sheet_properties.pageSetUpPr.fitToPage = True
wl.append(["Pipeline step", "Result"])
for c in wl[1]: c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="1B2540")
for k_, v_ in [("Source orders", stats["src_orders"]), ("Order lines extracted by SQL", stats["raw_rows"]), ("Duplicate lines removed", stats["duplicates_removed"]),
               ("Customer city values standardized", stats["city_fixed"]), ("Guest-checkout lines labelled", stats["guest_lines"]), ("Clean order lines", stats["clean_rows"]),
               ("Reconciliation: all source orders present", "PASS")]: wl.append([k_, v_])
wl.column_dimensions["A"].width = 46; wl.column_dimensions["B"].width = 14
wb.save(HERE / "Retail_Sales_Report.xlsx")

# =============================================================== 6. Power BI star schema + DAX
pb = HERE / "powerbi"
fact = df[["order_id", "order_date", "customer_id", "store_id", "product_id", "quantity", "revenue", "cost"]]
fact.to_csv(pb / "fact_sales.csv", index=False)
stores.to_csv(pb / "dim_store.csv", index=False); prods[["product_id", "product_name", "category"]].to_csv(pb / "dim_product.csv", index=False)
pd.DataFrame({"date": pd.date_range("2025-01-01", "2025-12-31")}).assign(month=lambda x: x.date.dt.strftime("%Y-%m"), quarter=lambda x: "Q" + x.date.dt.quarter.astype(str)).to_csv(pb / "dim_date.csv", index=False)
(pb / "measures.dax").write_text("""// Power BI measures (Fact_Sales related to Dim_Date[date], Dim_Store[store_id], Dim_Product[product_id])
Revenue = SUM ( Fact_Sales[revenue] )
Cost = SUM ( Fact_Sales[cost] )
Profit = [Revenue] - [Cost]
Margin % = DIVIDE ( [Profit], [Revenue] )
Orders = DISTINCTCOUNT ( Fact_Sales[order_id] )
Avg Order Value = DIVIDE ( [Revenue], [Orders] )
Revenue MoM % = VAR prev = CALCULATE ( [Revenue], DATEADD ( Dim_Date[date], -1, MONTH ) ) RETURN DIVIDE ( [Revenue] - prev, prev )
Store Rank = RANKX ( ALL ( Dim_Store[store_name] ), [Revenue] )
""")

# =============================================================== 7. preview image
BG, PN, TXT, MUT, LN = "#0b1020", "#141b30", "#eef2f8", "#8e9bb3", "#252e4a"
P1, C1, G1, K1, Y1 = "#7c5cff", "#22d3ee", "#34f5a5", "#ff6b9d", "#ffc857"
plt.rcParams.update({"font.family": "Inter", "text.color": TXT})
fig = plt.figure(figsize=(16, 9), facecolor=BG)
fig.text(.03, .95, "Retail Sales Pipeline: SQL > Python > Excel > Power BI", fontsize=21, fontweight="bold")
fig.text(.03, .915, "Demo project with simulated data · end-to-end from raw database to dashboard", fontsize=11, color=MUT)
sx = fig.add_axes([0, .62, 1, .27]); sx.set_xlim(0, 100); sx.set_ylim(0, 30); sx.axis("off")
stages = [("1  SQL extract", C1, [f"{stats['raw_rows']:,} order lines", "5 tables joined", f"{stats['src_orders']:,} orders"]),
          ("2  Python clean", P1, [f"{stats['duplicates_removed']} duplicates removed", f"{stats['city_fixed']:,} city names fixed", f"{stats['guest_lines']} guest lines labelled"]),
          ("3  Excel report", G1, ["Live formulas + charts", "Data-quality log", f"{orders_n:,} orders"]),
          ("4  Power BI model", K1, ["Star schema (4 CSVs)", "DAX measures", "Dashboard design"])]
for i, (t, col, ls) in enumerate(stages):
    x = 3 + i * 24.2
    sx.add_patch(FancyBboxPatch((x, 3), 21, 24, boxstyle="round,pad=0.4,rounding_size=1.2", fc=PN, ec=col, lw=2))
    sx.text(x + 1.5, 24.5, t, fontsize=13, fontweight="bold", color=col, va="top")
    for j, l in enumerate(ls): sx.text(x + 1.5, 18.5 - j * 4.9, l, fontsize=10.5, color=TXT, va="top")
    if i < 3: sx.add_patch(FancyArrowPatch((x + 21.6, 15), (x + 24, 15), arrowstyle="-|>", mutation_scale=18, color=MUT, lw=2))
fig.text(.03, .575, "Dashboard design preview (Power BI), drawn from the cleaned data", fontsize=12, fontweight="bold", color=MUT)
def pan(r, t):
    a = fig.add_axes(r, facecolor=PN); a.set_title(t, loc="left", fontsize=11, fontweight="bold", pad=8)
    for s in ["top", "right"]: a.spines[s].set_visible(False)
    for s in ["left", "bottom"]: a.spines[s].set_color(LN)
    a.tick_params(colors=MUT, labelsize=8.5); return a
for i, (l, v, c) in enumerate([("Revenue", f"${R/1e6:,.2f}M", P1), ("Profit", f"${P/1e6:,.2f}M", G1), ("Orders", f"{orders_n:,}", C1), ("Repeat customers", f"{repeat:.0%}", Y1)]):
    a = fig.add_axes([.03 + i * .06, .445, .055, .1], facecolor=PN) if False else None
ax = pan([.06, .07, .33, .42], "Monthly revenue ($K)")
ax.fill_between(range(12), by_month.revenue / 1e3, color=P1, alpha=.2); ax.plot(range(12), by_month.revenue / 1e3, color=C1, lw=3, marker="o")
ax.set_xticks(range(12)); ax.set_xticklabels([m[5:] for m in by_month.index]); ax.grid(axis="y", color=LN, lw=.6); ax.set_ylim(0)
ax = pan([.47, .07, .24, .42], "Revenue by store ($K)")
ax.barh(by_store.index[::-1], by_store.revenue[::-1] / 1e3, color=C1, height=.6)
for i, v in enumerate(by_store.revenue[::-1] / 1e3): ax.text(v + 3, i, f"{v:,.0f}", va="center", fontsize=8.5)
ax.set_xlim(0, by_store.revenue.max() / 1e3 * 1.18)
ax = pan([.79, .07, .19, .42], "Profit margin by category")
mm = by_cat.margin.sort_values()
ax.barh(mm.index, mm.values * 100, color=[K1 if v < .3 else G1 for v in mm.values], height=.6)
for i, v in enumerate(mm.values): ax.text(v * 100 + .8, i, f"{v:.0%}", va="center", fontsize=8.5)
ax.set_xlim(0, mm.max() * 100 * 1.22)
fig.text(.745, .555, f"Revenue \\${R/1e6:,.2f}M   ·   Profit \\${P/1e6:,.2f}M   ·   {orders_n:,} orders   ·   {repeat:.0%} repeat customers", fontsize=10.5, color=TXT, ha="right")
fig.savefig(HERE / "dashboard.png", dpi=110, facecolor=BG)

best = by_store.index[0]; low = mm.index[0]
F = [f"Pipeline processed {stats['raw_rows']:,} order lines from 5 source tables; found and removed {stats['duplicates_removed']} duplicate lines and standardized {stats['city_fixed']:,} of 3,000 customer city values, and reconciled all {stats['src_orders']:,} orders.",
     f"2025 revenue ${R/1e6:,.2f}M, profit ${P/1e6:,.2f}M ({P/R:.1%} margin); average order value ${R/orders_n:,.2f}.",
     f"Best store: {best} (${by_store.revenue.iloc[0]/1e3:,.0f}K). {low} is the lowest-margin category ({by_cat.margin[low]:.0%}) while {mm.index[-1]} earns {mm.values[-1]:.0%}.",
     f"{repeat:.0%} of known customers ordered more than once; {stats['guest_lines']:,} lines came from guest checkout with no customer record."]
(HERE / "findings.json").write_text(json.dumps(F))
(HERE / "stats.json").write_text(json.dumps(stats))
print("\n".join(F))
