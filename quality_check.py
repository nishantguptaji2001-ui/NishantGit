"""
Python automation: automatic data quality report (HTML) for any CSV file.

DEMO PROJECT. Point it at a CSV and it produces a single self-contained HTML report with a
quality score, the issues found, and a per-column profile. Without arguments it creates a
simulated dirty customer file and checks that.

Run:  python quality_check.py                  (demo file)
      python quality_check.py my_data.csv      (your file)
Output: report.html, findings.json (and customers_dirty.csv for the demo)
"""
import html, json, re, sys
from pathlib import Path
import numpy as np, pandas as pd

HERE = Path(__file__).parent

def make_demo():
    rng = np.random.default_rng(12)
    n = 2000
    first = ["Aarav", "Meera", "Kabir", "Isha", "Rohan", "Ananya", "Vikram", "Neha", "Arjun", "Sara", "Liam", "Emma", "Noah", "Olivia"]
    df = pd.DataFrame({
        "customer_id": [f"CU{i:05d}" for i in range(n)],
        "name": rng.choice(first, n),
        "email": [f"{rng.choice(first).lower()}{rng.integers(1, 999)}@{rng.choice(['gmail.com', 'yahoo.com', 'outlook.com'])}" for _ in range(n)],
        "phone": [f"+1{rng.integers(2000000000, 9999999999)}" for _ in range(n)],
        "country": rng.choice(["India", "USA", "UK", "Germany", "Canada"], n),
        "age": rng.integers(18, 70, n).astype(float),
        "signup_date": pd.to_datetime("2023-01-01") + pd.to_timedelta(rng.integers(0, 1000, n), unit="D"),
        "order_value": np.round(rng.gamma(2.2, 60, n), 2),
    })
    df["signup_date"] = df.signup_date.dt.strftime("%Y-%m-%d")
    def hit(col, frac, fn):
        idx = rng.choice(n, int(n * frac), replace=False); df.loc[idx, col] = [fn(v) for v in df.loc[idx, col]]
    hit("email", .035, lambda v: v.replace("@", "") if rng.random() < .5 else v.replace(".com", ""))
    hit("phone", .03, lambda v: v[:7])
    hit("country", .06, lambda v: v.upper() if rng.random() < .5 else " " + v + " ")
    hit("name", .02, lambda v: v.lower())
    hit("age", .02, lambda v: float(rng.choice([-4, 0, 135, 250])))
    hit("signup_date", .02, lambda v: "2031-02-30" if rng.random() < .5 else "not available")
    hit("order_value", .01, lambda v: v * 40)
    for col, f in [("age", .08), ("email", .05), ("phone", .04), ("order_value", .02)]:
        df.loc[rng.choice(n, int(n * f), replace=False), col] = np.nan
    df = pd.concat([df, df.sample(60, random_state=1)], ignore_index=True)
    df.to_csv(HERE / "customers_dirty.csv", index=False)
    return HERE / "customers_dirty.csv"

path = Path(sys.argv[1]) if len(sys.argv) > 1 else make_demo()
df = pd.read_csv(path, dtype=object)
rows, cols = df.shape
issues, profile = [], []          # issues: (severity, column, check, count, example)

def add(sev, col, check, count, example=""):
    if count > 0: issues.append((sev, col, check, int(count), str(example)[:60]))

dup_rows = int(df.duplicated().sum())
add("High", "(all columns)", "Exact duplicate rows", dup_rows)
id_col = next((c for c in df.columns if c.lower().endswith("id")), None)
if id_col: add("High", id_col, "Repeated IDs", int(df[id_col].duplicated().sum() - 0))

EMAIL, PHONE = re.compile(r"^[\w.+-]+@[\w-]+\.[\w.]+$"), re.compile(r"^\+?\d{10,15}$")
badrow = pd.Series(False, index=df.index)

def flag(mask):
    badrow.loc[mask.index[mask.fillna(False).astype(bool)]] = True

for c in df.columns:
    s = df[c]; nn = s.dropna(); lc = c.lower()
    miss = int(s.isna().sum()); add("Medium" if miss / rows > .05 else "Low", c, "Missing values", miss)
    st = nn.astype(str)
    sp = int((st != st.str.strip()).sum()); add("Low", c, "Leading/trailing spaces", sp, st[st != st.str.strip()].head(1).squeeze() if sp else "")
    kind = "text"
    num = pd.to_numeric(nn, errors="coerce")
    if len(nn) and num.notna().mean() > .9 and "id" not in lc and "phone" not in lc:
        kind = "number"
        q1, q3 = num.quantile([.25, .75]); iqr = q3 - q1
        m_out = (num < q1 - 3 * iqr) | (num > q3 + 3 * iqr); flag(m_out); out = int(m_out.sum()); add("Medium", c, "Extreme outliers (3x IQR)", out, f"max {num.max():,.0f}")
        if any(k in lc for k in ("age", "price", "value", "amount", "qty", "quantity")):
            flag(num <= 0); neg = int((num <= 0).sum()); add("High", c, "Zero or negative values", neg, f"min {num.min():,.0f}")
        if "age" in lc:
            flag(num > 110); bad = int((num > 110).sum()); add("High", c, "Impossible values (age over 110)", bad, f"max {num.max():,.0f}")
    elif "date" in lc:
        kind = "date"
        d = pd.to_datetime(nn, errors="coerce"); flag(d.isna()); bad = int(d.isna().sum()); add("High", c, "Invalid or unparseable dates", bad, nn[d.isna()].head(1).squeeze() if bad else "")
        flag(d > pd.Timestamp.today()); fut = int((d > pd.Timestamp.today()).sum()); add("Medium", c, "Dates in the future", fut)
    elif "email" in lc:
        m_ = ~st.str.strip().str.match(EMAIL); flag(m_); bad = int(m_.sum()); add("High", c, "Invalid email format", bad, st[m_].head(1).squeeze() if bad else "")
    elif "phone" in lc:
        m_ = ~st.str.replace(r"[\s-]", "", regex=True).str.match(PHONE); flag(m_); bad = int(m_.sum()); add("Medium", c, "Invalid phone number", bad)
    else:
        stripped = st.str.strip(); key = stripped.str.lower()
        dominant = stripped.groupby(key).agg(lambda x: x.value_counts().index[0])
        m_ = stripped != key.map(dominant); flag(m_); inc = int(m_.sum())
        add("Medium", c, "Inconsistent capitalization", inc, ", ".join(stripped[m_].unique()[:3]))
    profile.append(dict(col=c, kind=kind, missing=miss / rows, unique=int(nn.nunique()), top=", ".join(map(str, nn.value_counts().head(3).index))[:50]))

total_cells = rows * cols
completeness = 1 - df.isna().sum().sum() / total_cells
uniqueness = 1 - dup_rows / rows
validity = 1 - badrow.mean()      # share of rows with no invalid value
score = round(100 * (.4 * completeness + .2 * uniqueness + .4 * max(validity, 0)))
issues.sort(key=lambda x: ({"High": 0, "Medium": 1, "Low": 2}[x[0]], -x[3]))

# ------------------------------------------------------------------ HTML report
col = "#34f5a5" if score >= 85 else "#ffc857" if score >= 65 else "#ff6b9d"
sev_c = {"High": "#ff6b9d", "Medium": "#ffc857", "Low": "#8e9bb3"}
e = html.escape
html_doc = f"""<!doctype html><html><head><meta charset="utf-8"><title>Data quality report</title><style>
body{{font-family:Segoe UI,system-ui,sans-serif;background:#0b1020;color:#eef2f8;margin:0;padding:36px 48px}}
h1{{margin:0 0 4px;font-size:30px}} .sub{{color:#8e9bb3;margin-bottom:26px}} h2{{font-size:18px;margin:30px 0 12px}}
.top{{display:flex;gap:20px;align-items:stretch;flex-wrap:wrap}}
.ring{{width:150px;height:150px;border-radius:50%;background:conic-gradient({col} {score*3.6}deg,#252e4a 0);display:grid;place-items:center}}
.ring div{{width:114px;height:114px;border-radius:50%;background:#0b1020;display:grid;place-items:center;text-align:center}}
.ring b{{font-size:38px;color:{col};line-height:1}} .ring small{{color:#8e9bb3}}
.card{{background:#141b30;border:1px solid #252e4a;border-radius:14px;padding:16px 22px;min-width:160px}}
.card small{{color:#8e9bb3;display:block}} .card b{{font-size:26px}}
table{{width:100%;border-collapse:collapse;background:#141b30;border-radius:12px;overflow:hidden;font-size:14px}}
th{{text-align:left;background:#1b2540;padding:10px 14px;color:#c9d3e8}} td{{padding:9px 14px;border-top:1px solid #252e4a}}
.tag{{padding:2px 10px;border-radius:99px;font-size:12px;font-weight:600;color:#10131a}}
.bar{{height:8px;background:#252e4a;border-radius:8px;width:120px;display:inline-block;vertical-align:middle}} .bar i{{display:block;height:100%;border-radius:8px;background:#ff6b9d}}
code{{color:#22d3ee}}
</style></head><body>
<h1>Data Quality Report</h1><div class="sub">{e(path.name)} · {rows:,} rows · {cols} columns · generated automatically with Python (demo project, simulated data)</div>
<div class="top"><div class="ring"><div><span><b>{score}</b><br><small>/ 100</small></span></div></div>
<div class="card"><small>Completeness</small><b>{completeness:.1%}</b></div><div class="card"><small>Uniqueness</small><b>{uniqueness:.1%}</b></div>
<div class="card"><small>Validity</small><b>{max(validity,0):.1%}</b></div><div class="card"><small>Issues found</small><b>{len(issues)}</b></div>
<div class="card"><small>High severity</small><b style="color:#ff6b9d">{sum(1 for i in issues if i[0]=='High')}</b></div></div>
<h2>Issues to fix</h2><table><tr><th>Severity</th><th>Column</th><th>Check</th><th>Rows affected</th><th>Share</th><th>Example</th></tr>
{''.join(f"<tr><td><span class='tag' style='background:{sev_c[s]}'>{s}</span></td><td><code>{e(c)}</code></td><td>{e(k)}</td><td>{n:,}</td><td>{n/rows:.1%}</td><td>{e(ex)}</td></tr>" for s,c,k,n,ex in issues)}</table>
<h2>Column profile</h2><table><tr><th>Column</th><th>Type</th><th>Missing</th><th></th><th>Unique values</th><th>Most common</th></tr>
{''.join(f"<tr><td><code>{e(p['col'])}</code></td><td>{p['kind']}</td><td>{p['missing']:.1%}</td><td><span class='bar'><i style='width:{min(100,p['missing']*400):.0f}%'></i></span></td><td>{p['unique']:,}</td><td>{e(p['top'])}</td></tr>" for p in profile)}</table>
<p class="sub" style="margin-top:24px">Score = 40% completeness + 20% uniqueness + 40% validity (share of rows with no invalid value). It is a screening tool, not a substitute for knowing the business rules behind the data.</p>
</body></html>"""
(HERE / "report.html").write_text(html_doc)
hi = [i for i in issues if i[0] == "High"]
F = [f"Quality score {score}/100 on {rows:,} rows and {cols} columns, with {len(issues)} issues found ({len(hi)} high severity).",
     f"Checks run automatically: duplicates, missing values, whitespace, outliers, impossible values, invalid dates, email and phone formats, inconsistent capitalization.",
     f"Largest problems: " + "; ".join(f"{k.lower()} in {c} ({n:,})" for s, c, k, n, ex in issues[:3]) + ".",
     "The report is one self-contained HTML file that can be emailed to the data owner."]
(HERE / "findings.json").write_text(json.dumps(F))
print("\n".join(F))
