"""
Project 3: Automated Monthly Excel Report (Python, pandas, openpyxl)

DEMO PROJECT. The raw export is simulated, with the kinds of problems real
exports have (duplicates, inconsistent text, mixed date formats, blanks).
The script cleans it, logs every fix, and builds a formatted Excel report
with live formulas and charts. Next month: drop in the new CSV, run the
script, and the report is rebuilt in seconds.

Run:  python monthly_report.py
Output: raw_export.csv, Monthly_Sales_Report.xlsx
"""
import numpy as np
import pandas as pd
from pathlib import Path
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.formatting.rule import DataBarRule
from openpyxl.utils import get_column_letter

HERE = Path(__file__).parent
RAW = HERE / "raw_export.csv"

# ------------------------------------------------------------------ 0. fake raw export (skip if you have a real one)
def make_raw():
    rng = np.random.default_rng(11)
    n = 1500
    d = pd.DataFrame({
        "OrderID": np.arange(5000, 5000 + n),
        "Date": pd.to_datetime(rng.choice(pd.date_range("2025-10-01", "2025-12-31"), n)),
        "Region": rng.choice(["North", "South", "East", "West"], n, p=[.2, .2, .35, .25]),
        "Product": rng.choice(["Laptop", "Monitor", "Keyboard", "Headset", "Webcam"], n,
                              p=[.15, .2, .25, .25, .15]),
        "Units": rng.integers(1, 8, n),
    })
    price = {"Laptop": 780, "Monitor": 210, "Keyboard": 45, "Headset": 70, "Webcam": 55}
    d["Amount"] = (d.Units * d.Product.map(price) * rng.uniform(.9, 1.05, n)).round(2)
    # inject typical real-world mess
    d["Date"] = d["Date"].dt.strftime("%Y-%m-%d")
    idx = rng.choice(n, 180, replace=False); d.loc[idx, "Date"] = pd.to_datetime(d.loc[idx, "Date"]).dt.strftime("%d/%m/%Y")
    idx = rng.choice(n, 140, replace=False); d.loc[idx, "Region"] = d.loc[idx, "Region"].str.upper()
    idx = rng.choice(n, 120, replace=False); d.loc[idx, "Region"] = " " + d.loc[idx, "Region"].str.lower() + " "
    idx = rng.choice(n, 60, replace=False);  d.loc[idx, "Amount"] = np.nan
    idx = rng.choice(n, 25, replace=False);  d.loc[idx, "Product"] = np.nan
    d = pd.concat([d, d.sample(45, random_state=3)], ignore_index=True)   # duplicates
    d.sample(frac=1, random_state=5).to_csv(RAW, index=False)

if not RAW.exists():
    make_raw()

# ------------------------------------------------------------------ 1. clean
log = []
df = pd.read_csv(RAW)
log.append(("Rows in raw export", len(df)))

before = len(df); df = df.drop_duplicates(); log.append(("Exact duplicate rows removed", before - len(df)))

messy_region = (df.Region != df.Region.str.strip().str.title()).sum()
df["Region"] = df.Region.str.strip().str.title()
log.append(("Region values standardized (spaces / capitalization)", int(messy_region)))

iso = df.Date.str.match(r"^\d{4}-\d{2}-\d{2}$")
log.append(("Dates converted from DD/MM/YYYY to a real date", int((~iso).sum())))
df["Date"] = np.where(iso, pd.to_datetime(df.Date, format="%Y-%m-%d", errors="coerce"),
                      pd.to_datetime(df.Date, format="%d/%m/%Y", errors="coerce"))
df["Date"] = pd.to_datetime(df.Date)

missing_prod = df.Product.isna().sum()
df["Product"] = df.Product.fillna("Unknown")
log.append(("Missing product names labelled 'Unknown'", int(missing_prod)))

# missing amounts: fill with the median price-per-unit for that product x units (documented, not hidden)
missing_amt = df.Amount.isna().sum()
unit_price = (df.Amount / df.Units).groupby(df.Product).transform("median")
df["Amount"] = df.Amount.fillna((unit_price * df.Units).round(2))
df["Amount"] = df.Amount.fillna(df.Amount.median())
log.append(("Missing amounts estimated (median unit price of product x units)", int(missing_amt)))
log.append(("Rows in cleaned data", len(df)))

df = df.sort_values("Date").reset_index(drop=True)
df["Month"] = df.Date.dt.strftime("%Y-%m")

# ------------------------------------------------------------------ 2. workbook
wb = Workbook()
ws = wb.active; ws.title = "Summary"
wd = wb.create_sheet("Data")
wl = wb.create_sheet("Cleaning Log")

NAVY, PURPLE, LIGHT = "1B2540", "7C5CFF", "EEF0FB"
hfont = Font(bold=True, color="FFFFFF"); hfill = PatternFill("solid", fgColor=NAVY)
thin = Side(style="thin", color="D5D9EA"); box = Border(left=thin, right=thin, top=thin, bottom=thin)

# --- Data sheet
cols = ["OrderID", "Date", "Month", "Region", "Product", "Units", "Amount"]
wd.append(cols)
for r in df[cols].itertuples(index=False):
    wd.append([r.OrderID, r.Date.to_pydatetime(), r.Month, r.Region, r.Product, int(r.Units), float(r.Amount)])
for c in wd[1]: c.font = hfont; c.fill = hfill; c.alignment = Alignment(horizontal="center")
for row in wd.iter_rows(min_row=2):
    row[1].number_format = "dd-mmm-yyyy"; row[6].number_format = '"$"#,##0.00'
for i, w in enumerate([10, 14, 10, 10, 12, 8, 12], 1): wd.column_dimensions[get_column_letter(i)].width = w
wd.freeze_panes = "A2"; wd.auto_filter.ref = wd.dimensions
last = wd.max_row

# --- Cleaning log
wl["A1"] = "What the script cleaned"; wl["A1"].font = Font(bold=True, size=14)
wl.append([]); wl.append(["Step", "Count"])
for c in wl[3]: c.font = hfont; c.fill = hfill
for k, v in log: wl.append([k, v])
wl.column_dimensions["A"].width = 68; wl.column_dimensions["B"].width = 12

# --- Summary sheet (all numbers are live formulas on the Data sheet)
ws.sheet_view.showGridLines = False
ws["B2"] = "Quarterly Sales Report · Q4 2025"; ws["B2"].font = Font(bold=True, size=20, color=NAVY)
ws["B3"] = "Demo project · simulated data · generated automatically with Python"; ws["B3"].font = Font(italic=True, color="6B7592")

kpis = [("Total revenue", f"=SUM(Data!G2:G{last})", '"$"#,##0'),
        ("Orders", f"=COUNTA(Data!A2:A{last})", "#,##0"),
        ("Avg order value", f"=AVERAGE(Data!G2:G{last})", '"$"#,##0'),
        ("Units sold", f"=SUM(Data!F2:F{last})", "#,##0")]
for i, (lbl, f, fmt) in enumerate(kpis):
    c = 2 + i * 3
    ws.merge_cells(start_row=5, start_column=c, end_row=5, end_column=c + 1)
    ws.merge_cells(start_row=6, start_column=c, end_row=6, end_column=c + 1)
    a, b = ws.cell(5, c, lbl), ws.cell(6, c, f)
    a.font = Font(color="6B7592", size=10); b.font = Font(bold=True, size=20, color=PURPLE); b.number_format = fmt
    for rr in (5, 6):
        for cc in (c, c + 1): ws.cell(rr, cc).fill = PatternFill("solid", fgColor=LIGHT)
    a.alignment = b.alignment = Alignment(horizontal="left", indent=1, vertical="center")
ws.row_dimensions[6].height = 34

def table(top, title, header, items, formula, fmt='"$"#,##0'):
    ws.cell(top, 2, title).font = Font(bold=True, size=13, color=NAVY)
    for j, h in enumerate(header):
        c = ws.cell(top + 1, 2 + j, h); c.font = hfont; c.fill = hfill; c.alignment = Alignment(horizontal="center")
    for i, it in enumerate(items):
        r = top + 2 + i
        ws.cell(r, 2, it).border = box
        c = ws.cell(r, 3, formula(r)); c.number_format = fmt; c.border = box
    return top + 2, top + 1 + len(items)

regions = sorted(df.Region.unique()); months = sorted(df.Month.unique()); products = sorted(df.Product.unique())
r1, r2 = table(8, "Revenue by region", ["Region", "Revenue"], regions,
               lambda r: f'=SUMIFS(Data!$G$2:$G${last},Data!$D$2:$D${last},B{r})')
m1, m2 = table(8 + len(regions) + 4, "Revenue by month", ["Month", "Revenue"], months,
               lambda r: f'=SUMIFS(Data!$G$2:$G${last},Data!$C$2:$C${last},B{r})')
p1, p2 = table(m2 + 3, "Revenue by product", ["Product", "Revenue"], products,
               lambda r: f'=SUMIFS(Data!$G$2:$G${last},Data!$E$2:$E${last},B{r})')
for a, b in ((r1, r2), (m1, m2), (p1, p2)):
    ws.conditional_formatting.add(f"C{a}:C{b}", DataBarRule(start_type="num", start_value=0, end_type="max", color=PURPLE))

def style(ch, title):
    ch.title = title; ch.height = 7.2; ch.width = 15; ch.legend = None
bc = BarChart(); bc.type = "col"; style(bc, "Revenue by region")
bc.add_data(Reference(ws, min_col=3, min_row=r1 - 1, max_row=r2), titles_from_data=True)
bc.set_categories(Reference(ws, min_col=2, min_row=r1, max_row=r2)); bc.series[0].graphicalProperties.solidFill = PURPLE
ws.add_chart(bc, "F8")
lc = LineChart(); style(lc, "Revenue by month")
lc.add_data(Reference(ws, min_col=3, min_row=m1 - 1, max_row=m2), titles_from_data=True)
lc.set_categories(Reference(ws, min_col=2, min_row=m1, max_row=m2)); lc.series[0].graphicalProperties.line.solidFill = "22D3EE"; lc.series[0].graphicalProperties.line.width = 38000
ws.add_chart(lc, f"F{8 + 16}")
pc = BarChart(); pc.type = "bar"; style(pc, "Revenue by product")
pc.add_data(Reference(ws, min_col=3, min_row=p1 - 1, max_row=p2), titles_from_data=True)
pc.set_categories(Reference(ws, min_col=2, min_row=p1, max_row=p2)); pc.series[0].graphicalProperties.solidFill = "34F5A5"
ws.add_chart(pc, f"F{8 + 32}")

ws.column_dimensions["A"].width = 3
ws.page_setup.orientation = "landscape"; ws.page_setup.fitToWidth = 1; ws.page_setup.fitToHeight = 1
ws.sheet_properties.pageSetUpPr.fitToPage = True
for col in "BCDEFGHIJKLM": ws.column_dimensions[col].width = 15

wb.save(HERE / "Monthly_Sales_Report.xlsx")
print("\n".join(f"{k}: {v}" for k, v in log))
print("Saved Monthly_Sales_Report.xlsx")
