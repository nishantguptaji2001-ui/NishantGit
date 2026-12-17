"""
Python automation: consolidate many messy monthly files into one clean workbook.

DEMO PROJECT. Twelve monthly sales exports are simulated with the kinds of differences real
teams produce: different column names, delimiters, date formats, currency symbols, blank rows
and a missing column. The script standardizes everything, logs each fix, and writes one
Excel workbook plus a CSV.

Run:  python consolidate.py            (creates demo input files on first run)
      python consolidate.py my_folder  (consolidate your own folder of CSV files)
Output: consolidated.xlsx, consolidated.csv, run_log.txt, summary.png, findings.json
"""
import csv, io, json, re, sys
from pathlib import Path
import numpy as np, pandas as pd

HERE = Path(__file__).parent
INPUT = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "input"

# ------------------------------------------------------------------ demo input
def make_demo_input():
    INPUT.mkdir(exist_ok=True)
    rng = np.random.default_rng(8)
    regions, prods = ["North", "South", "East", "West"], {"Laptop": 780, "Monitor": 210, "Keyboard": 45, "Headset": 70, "Webcam": 55}
    layouts = [
        (",", ["Order ID", "Order Date", "Customer", "Region", "Product", "Qty", "Amount (USD)"], "%Y-%m-%d", "plain"),
        (",", ["order_id", "date", "customer_name", "region", "product", "quantity", "total"], "%d/%m/%Y", "dollar"),
        (";", ["OrderID", "Date", "Customer", "Region", "Product", "Units", "Revenue"], "%d.%m.%Y", "comma"),
    ]
    for i in range(12):
        sep, cols, fmt, money = layouts[i % 3]
        n = int(rng.integers(220, 320)) + i * 8
        rows = []
        for k in range(n):
            p = rng.choice(list(prods)); q = int(rng.integers(1, 7)); amt = round(q * prods[p] * rng.uniform(.9, 1.05), 2)
            d = pd.Timestamp(2025, i + 1, int(rng.integers(1, 28)))
            a = f"${amt:,.2f}" if money == "dollar" else (f"{amt:,.2f}".replace(",", " ").replace(".", ",") if money == "comma" else amt)
            rows.append([f"{2000 + i * 400 + k}", d.strftime(fmt), f"Customer {int(rng.integers(1, 900))}", rng.choice(regions), p, q, a])
        if i == 4:  # this month has no Region column
            cols = [c for c in cols if c.lower() not in ("region",)]; rows = [r[:3] + r[4:] for r in rows]
        if i in (2, 7):  # blank rows and a duplicate
            rows.insert(5, [""] * len(cols)); rows.append(rows[3])
        if i == 9:
            cols = cols + ["Notes"]; rows = [r + ["call back"] for r in rows]
        with open(INPUT / f"sales_2025_{i+1:02d}.csv", "w", newline="") as f:
            w = csv.writer(f, delimiter=sep); w.writerow(cols); w.writerows(rows)

if not INPUT.exists() or not list(INPUT.glob("*.csv")):
    make_demo_input()

# ------------------------------------------------------------------ consolidate
ALIASES = {
    "order_id": {"orderid", "id", "ordernumber"}, "order_date": {"orderdate", "date", "purchasedate"},
    "customer": {"customer", "customername", "client"}, "region": {"region", "area", "territory"},
    "product": {"product", "item", "sku"}, "quantity": {"qty", "quantity", "units"},
    "amount": {"amountusd", "amount", "total", "revenue", "sales"},
}
LOOKUP = {a: canon for canon, s in ALIASES.items() for a in s}
DATE_FORMATS = ["%Y-%m-%d", "%d/%m/%Y", "%d.%m.%Y", "%m-%d-%Y"]
log, frames, per_file = [], [], []

def say(msg): log.append(msg); print(msg)

def parse_money(v):
    if pd.isna(v): return np.nan
    s = re.sub(r"[^\d,.\-]", "", str(v).replace("\u00a0", "").replace(" ", ""))
    if "," in s and "." in s: s = s.replace(",", "")
    elif "," in s: s = s.replace(",", ".")
    try: return float(s)
    except ValueError: return np.nan

def parse_date(v):
    for f in DATE_FORMATS:
        try: return pd.to_datetime(v, format=f)
        except (ValueError, TypeError): pass
    return pd.NaT

files = sorted(INPUT.glob("*.csv"))
say(f"Found {len(files)} files in {INPUT.name}/")
for f in files:
    text = f.read_text(encoding="utf-8-sig")
    sep = csv.Sniffer().sniff(text[:2000], delimiters=",;\t|").delimiter
    raw = pd.read_csv(io.StringIO(text), sep=sep, dtype=str)
    n_raw = len(raw)
    raw.columns = [LOOKUP.get(re.sub(r"[^a-z0-9]", "", c.lower()), c) for c in raw.columns]
    dropped_cols = [c for c in raw.columns if c not in ALIASES]
    raw = raw.drop(columns=dropped_cols)
    blank = raw.isna().all(axis=1).sum(); raw = raw.dropna(how="all")
    missing_cols = [c for c in ALIASES if c not in raw.columns]
    for c in missing_cols: raw[c] = "Unknown" if c == "region" else np.nan
    raw["order_date"] = raw.order_date.map(parse_date)
    raw["amount"] = raw.amount.map(parse_money)
    raw["quantity"] = pd.to_numeric(raw.quantity, errors="coerce")
    bad = raw[["order_date", "amount", "quantity"]].isna().any(axis=1).sum()
    raw = raw.dropna(subset=["order_date", "amount", "quantity"])
    raw["source_file"] = f.name
    frames.append(raw[list(ALIASES) + ["source_file"]])
    per_file.append(dict(file=f.name, delimiter=repr(sep), raw_rows=n_raw, blank_rows=int(blank), bad_rows=int(bad), kept=len(raw),
                         unknown_columns=",".join(dropped_cols) or "-", missing_columns=",".join(missing_cols) or "-"))
    say(f"  {f.name}: {n_raw} rows, delimiter {sep!r}; {blank} blank, {bad} unparseable; "
        f"ignored columns [{', '.join(dropped_cols) or '-'}]; filled missing [{', '.join(missing_cols) or '-'}]")

df = pd.concat(frames, ignore_index=True)
before = len(df)
df = df.drop_duplicates(subset=["order_id", "order_date", "customer", "product", "quantity", "amount"])
dups = before - len(df)
df["order_id"] = df.order_id.astype(str)
df["quantity"] = df.quantity.astype(int)
df["month"] = df.order_date.dt.strftime("%Y-%m")
df = df.sort_values(["order_date", "order_id"]).reset_index(drop=True)
say(f"Combined {before} rows; removed {dups} duplicates; final {len(df)} rows.")

# ------------------------------------------------------------------ outputs
pf = pd.DataFrame(per_file)
monthly = df.groupby("month").agg(orders=("order_id", "count"), units=("quantity", "sum"), revenue=("amount", "sum")).round(2).reset_index()
by_region = df.groupby("region").agg(orders=("order_id", "count"), revenue=("amount", "sum")).round(2).reset_index().sort_values("revenue", ascending=False)
by_product = df.groupby("product").agg(units=("quantity", "sum"), revenue=("amount", "sum")).round(2).reset_index().sort_values("revenue", ascending=False)
with pd.ExcelWriter(HERE / "consolidated.xlsx", engine="openpyxl") as xw:
    df.to_excel(xw, "Data", index=False); monthly.to_excel(xw, "Monthly", index=False)
    by_region.to_excel(xw, "By region", index=False); by_product.to_excel(xw, "By product", index=False); pf.to_excel(xw, "File log", index=False)
    for ws in xw.book.worksheets:
        ws.freeze_panes = "A2"
        for col in ws.columns: ws.column_dimensions[col[0].column_letter].width = 16
df.to_csv(HERE / "consolidated.csv", index=False)
(HERE / "run_log.txt").write_text("\n".join(log))

F = [f"{len(files)} files with 3 different layouts (comma, semicolon, different headers and date formats) merged into one table of {len(df):,} orders.",
     f"Cleaned automatically: {int(pf.blank_rows.sum())} blank rows and {dups} duplicate rows removed, amounts like $1,234.50 and 1 234,50 converted to numbers, 3 different date formats unified.",
     f"One file had no Region column; its rows were labelled 'Unknown' instead of failing the run." if (pf.missing_columns != "-").any() else "All files had every column.",
     f"Total revenue ${df.amount.sum()/1e6:,.2f}M; the whole run takes seconds instead of an afternoon of copy-paste."]
(HERE / "findings.json").write_text(json.dumps(F))

# ------------------------------------------------------------------ summary picture
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
plt.rcParams.update({"font.family": "Inter", "text.color": "#eef2f8"})
BG, PN, MUT, LN = "#0b1020", "#141b30", "#8e9bb3", "#252e4a"
fig = plt.figure(figsize=(16, 9), facecolor=BG)
fig.text(.04, .945, "Multi-file Consolidator", fontsize=22, fontweight="bold")
fig.text(.04, .91, "Demo project with simulated data · Python, pandas · 12 messy files in, 1 clean workbook out", fontsize=11, color=MUT)
ax = fig.add_axes([.04, .08, .46, .78], facecolor="#0A0F1D"); ax.set_xticks([]); ax.set_yticks([])
for s in ax.spines.values(): s.set_color(LN)
ax.text(.03, .965, "$ python consolidate.py", color="#34f5a5", family="DejaVu Sans Mono", fontsize=10.5, transform=ax.transAxes, va="top")
lines = [log[0]]
for r in pf.itertuples():
    note = ("no Region column: filled 'Unknown'" if r.missing_columns != "-" else "") + (f"extra column '{r.unknown_columns}' ignored" if r.unknown_columns != "-" else "") + (f"{r.blank_rows} blank row removed" if r.blank_rows else "")
    lines.append(f"{r.file[6:-4]}  {r.raw_rows:>4} rows  sep {r.delimiter:<4} {('| ' + note) if note else ''}")
lines += ["", log[-1]]
for i, l in enumerate(lines):
    ax.text(.03, .925 - i * .052, l, family="DejaVu Sans Mono", fontsize=9, color="#C9D3E8" if i not in (0, len(lines) - 1) else "#ffc857", transform=ax.transAxes, va="top")
ax.set_title("Run log", loc="left", fontsize=12, fontweight="bold", pad=8)

ax = fig.add_axes([.56, .50, .41, .36], facecolor=PN)
x = np.arange(len(pf))
ax.bar(x, pf.kept, color="#7c5cff", label="Rows kept", width=.7)
ax.bar(x, pf.blank_rows + pf.bad_rows, bottom=pf.kept, color="#ff6b9d", label="Blank / unparseable", width=.7)
ax.set_xticks(x); ax.set_xticklabels([f[11:13] for f in pf.file], color=MUT, fontsize=9); ax.tick_params(colors=MUT)
ax.legend(frameon=False, labelcolor="#eef2f8", fontsize=9, loc="upper left"); ax.set_title("Rows per monthly file", loc="left", fontsize=12, fontweight="bold", pad=8)
for s in ["top", "right"]: ax.spines[s].set_visible(False)
for s in ["left", "bottom"]: ax.spines[s].set_color(LN)

ax = fig.add_axes([.56, .08, .41, .32], facecolor=PN)
ax.plot(monthly.month.str[5:], monthly.revenue / 1e3, color="#22d3ee", lw=3, marker="o")
ax.fill_between(range(len(monthly)), monthly.revenue / 1e3, color="#22d3ee", alpha=.15)
ax.set_title("Consolidated monthly revenue ($K)", loc="left", fontsize=12, fontweight="bold", pad=8); ax.tick_params(colors=MUT)
for s in ["top", "right"]: ax.spines[s].set_visible(False)
for s in ["left", "bottom"]: ax.spines[s].set_color(LN)
ax.grid(axis="y", color=LN, lw=.6)
fig.savefig(HERE / "summary.png", dpi=110, facecolor=BG)
