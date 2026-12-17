"""
Python automation: weekly KPI report as a PDF, plus a ready-to-send email.

DEMO PROJECT with simulated data. Reads daily sales, compares the last full week with the
previous one, draws charts, writes a branded PDF (reportlab) and an email file (.eml) with
the PDF attached. Sending by SMTP is built in but OFF by default.

Run:  python weekly_report.py                 (builds PDF and weekly_email.eml)
      python weekly_report.py --send          (also sends; needs SMTP_HOST, SMTP_USER, SMTP_PASS, MAIL_TO env vars)
Output: sales_daily.csv, Weekly_KPI_Report.pdf, weekly_email.eml, preview.png, findings.json
"""
import json, os, smtplib, ssl, sys
from email.message import EmailMessage
from pathlib import Path
import numpy as np, pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image

HERE = Path(__file__).parent
rng = np.random.default_rng(21)

# ----------------------------------------------------------------- demo data: 26 weeks ending Sunday 2026-12-13
days = pd.date_range("2026-06-22", "2026-12-13")
channels = ["Online", "Retail store", "Marketplace", "Wholesale"]
rows = []
for d in days:
    wk = (d - days[0]).days / 7
    for ch, base, share in zip(channels, [900, 650, 420, 300], [1, 1, 1, 1]):
        orders = max(5, int(rng.poisson(base / 28 * (1 + .012 * wk) * (1.25 if d.dayofweek >= 5 and ch != "Wholesale" else 1))))
        if d.dayofweek == 0 and ch == "Online": orders = int(orders * (0.82 if d.week == 49 else 1))   # a soft Monday in the last week
        aov = rng.normal({"Online": 62, "Retail store": 48, "Marketplace": 41, "Wholesale": 380}[ch], 5)
        rows.append([d, ch, orders, round(orders * aov, 2), int(orders * rng.uniform(.18, .32))])
df = pd.DataFrame(rows, columns=["date", "channel", "orders", "revenue", "new_customers"])
df.to_csv(HERE / "sales_daily.csv", index=False)

# ----------------------------------------------------------------- KPIs
df["week"] = df.date.dt.to_period("W-SUN")
wk = df.groupby("week").agg(revenue=("revenue", "sum"), orders=("orders", "sum"), new_customers=("new_customers", "sum"))
wk["aov"] = wk.revenue / wk.orders
cur, prev = wk.iloc[-1], wk.iloc[-2]
label = f"{wk.index[-1].start_time:%d %b} to {wk.index[-1].end_time:%d %b %Y}"
chw = df[df.week == wk.index[-1]].groupby("channel").revenue.sum().sort_values(ascending=False)
chp = df[df.week == wk.index[-2]].groupby("channel").revenue.sum()
chg = ((chw - chp) / chp).sort_values()
def pct(a, b): return (a - b) / b

# ----------------------------------------------------------------- charts
BLUE, VIO, GRN, PNK = "#3b5bdb", "#7c5cff", "#12b886", "#f06595"
plt.rcParams.update({"font.family": "Inter"})
fig, ax = plt.subplots(figsize=(8, 3.1), dpi=170)
last12 = wk.tail(12)
ax.bar(range(12), last12.revenue / 1e3, color=[VIO] * 11 + [BLUE], width=.65)
ax.plot(range(12), last12.revenue.rolling(3, min_periods=1).mean() / 1e3, color=PNK, lw=2, label="3-week average")
ax.set_xticks(range(12)); ax.set_xticklabels([p.start_time.strftime("%d %b") for p in last12.index], fontsize=7, rotation=0)
ax.set_ylabel("Revenue ($K)", fontsize=8); ax.legend(frameon=False, fontsize=8, loc="upper left")
for s in ["top", "right"]: ax.spines[s].set_visible(False)
ax.grid(axis="y", color="#e5e5e5", lw=.6); ax.set_axisbelow(True); ax.tick_params(labelsize=8)
fig.tight_layout(); fig.savefig(HERE / "chart_trend.png"); plt.close(fig)

fig, ax = plt.subplots(figsize=(4, 2.9), dpi=170)
ax.barh(chg.index, chg.values * 100, color=[GRN if v >= 0 else PNK for v in chg.values], height=.55)
for i, v in enumerate(chg.values): ax.text(v * 100 + (.4 if v >= 0 else -.4), i, f"{v:+.1%}", va="center", ha="left" if v >= 0 else "right", fontsize=8)
ax.axvline(0, color="#999", lw=.8); ax.set_title("Revenue change by channel (WoW)", fontsize=9, loc="left")
lim = max(abs(chg.values)) * 100 * 1.5; ax.set_xlim(-lim, lim); ax.tick_params(labelsize=8)
for s in ["top", "right", "left"]: ax.spines[s].set_visible(False)
fig.tight_layout(); fig.savefig(HERE / "chart_channels.png"); plt.close(fig)

# ----------------------------------------------------------------- insights
best, worst = chg.index[-1], chg.index[0]
bullets = [
    f"Revenue was ${cur.revenue:,.0f}, {pct(cur.revenue, prev.revenue):+.1%} versus the previous week; orders {pct(cur.orders, prev.orders):+.1%}.",
    f"Average order value was ${cur.aov:,.2f} ({pct(cur.aov, prev.aov):+.1%}).",
    f"Strongest channel: {best} ({chg[best]:+.1%}). Weakest channel: {worst} ({chg[worst]:+.1%}).",
    f"New customers: {int(cur.new_customers):,} ({pct(cur.new_customers, prev.new_customers):+.1%}).",
]

# ----------------------------------------------------------------- PDF
OUT = HERE / "Weekly_KPI_Report.pdf"
ss = getSampleStyleSheet()
H = ParagraphStyle("H", parent=ss["Title"], fontSize=22, leading=28, textColor=colors.HexColor("#1b2540"), alignment=0, spaceAfter=2)
Sub = ParagraphStyle("S", parent=ss["Normal"], fontSize=9.5, textColor=colors.HexColor("#6b7592"), spaceAfter=14)
H2 = ParagraphStyle("H2", parent=ss["Heading2"], fontSize=13, textColor=colors.HexColor("#1b2540"), spaceBefore=12, spaceAfter=6)
B = ParagraphStyle("B", parent=ss["Normal"], fontSize=10, leading=15)
doc = SimpleDocTemplate(str(OUT), pagesize=A4, leftMargin=1.8 * cm, rightMargin=1.8 * cm, topMargin=1.6 * cm, bottomMargin=1.6 * cm)
story = [Paragraph("Weekly KPI Report", H), Paragraph(f"Week of {label} · demo project with simulated data · generated automatically with Python", Sub)]
K0 = ParagraphStyle("K0", parent=B, fontSize=8, leading=11, textColor=colors.HexColor("#6b7592"))
K1 = ParagraphStyle("K1", parent=B, fontSize=17, leading=24, fontName="Helvetica-Bold")
K2 = ParagraphStyle("K2", parent=B, fontSize=9, leading=12)
def k(lbl, v, d):
    c = "#12b886" if d >= 0 else "#e03131"
    return [Paragraph(lbl, K0), Paragraph(v, K1), Paragraph(f"<font color='{c}'>{d:+.1%}</font> vs last week", K2)]
t = Table([[k("Revenue", f"${cur.revenue/1e3:,.1f}K", pct(cur.revenue, prev.revenue)), k("Orders", f"{int(cur.orders):,}", pct(cur.orders, prev.orders)),
            k("Avg order value", f"${cur.aov:,.2f}", pct(cur.aov, prev.aov)), k("New customers", f"{int(cur.new_customers):,}", pct(cur.new_customers, prev.new_customers))]],
          colWidths=[4.35 * cm] * 4)
t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), .6, colors.HexColor("#d5d9ea")), ("INNERGRID", (0, 0), (-1, -1), .6, colors.HexColor("#d5d9ea")),
                       ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f4f5fc")), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
story += [t, Paragraph("Revenue, last 12 weeks", H2), Image(str(HERE / "chart_trend.png"), width=17.2 * cm, height=17.2 * cm * 3.1 / 8)]
story += [Paragraph("What changed this week", H2)] + [Paragraph("• " + b, B) for b in bullets]
tbl = [["Channel", "This week", "Last week", "Change"]] + [[c, f"${chw[c]:,.0f}", f"${chp[c]:,.0f}", f"{(chw[c]-chp[c])/chp[c]:+.1%}"] for c in chw.index]
t2 = Table(tbl, colWidths=[3.2 * cm, 2.9 * cm, 2.9 * cm, 2.3 * cm])
t2.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1b2540")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("FONTSIZE", (0, 0), (-1, -1), 9.5),
                        ("ALIGN", (1, 0), (-1, -1), "RIGHT"), ("GRID", (0, 0), (-1, -1), .4, colors.HexColor("#d5d9ea")), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f4f5fc")])]))
side = Table([[t2, Image(str(HERE / "chart_channels.png"), width=6.2 * cm, height=6.2 * cm * 2.9 / 4)]], colWidths=[11.6 * cm, 6.2 * cm])
side.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
story += [Paragraph("Channel detail", H2), side]
doc.build(story)

# ----------------------------------------------------------------- email file (and optional send)
msg = EmailMessage()
msg["Subject"] = f"Weekly KPI report: {label}"
msg["From"] = os.getenv("MAIL_FROM", "reports@example.com"); msg["To"] = os.getenv("MAIL_TO", "team@example.com")
text = "Hi team,\n\nHere is this week's KPI summary:\n\n" + "\n".join("- " + b for b in bullets) + "\n\nThe full PDF is attached.\n"
msg.set_content(text)
msg.add_alternative("<html><body style='font-family:Segoe UI,Arial'><p>Hi team,</p><p>Here is this week's KPI summary:</p><ul>" + "".join(f"<li>{b}</li>" for b in bullets) + "</ul><p>The full PDF is attached.</p></body></html>", subtype="html")
msg.add_attachment(OUT.read_bytes(), maintype="application", subtype="pdf", filename=OUT.name)
(HERE / "weekly_email.eml").write_bytes(bytes(msg))
if "--send" in sys.argv:
    with smtplib.SMTP_SSL(os.environ["SMTP_HOST"], 465, context=ssl.create_default_context()) as s:
        s.login(os.environ["SMTP_USER"], os.environ["SMTP_PASS"]); s.send_message(msg)
    print("Email sent.")

F = [f"One command turns daily sales data into a branded PDF with KPI tiles, a 12-week trend chart, a channel table and written highlights.",
     f"This week: revenue ${cur.revenue:,.0f} ({pct(cur.revenue, prev.revenue):+.1%} WoW), orders {pct(cur.orders, prev.orders):+.1%}, average order value ${cur.aov:,.2f}.",
     "Also builds an email file with the PDF attached; SMTP sending is included but switched off by default (credentials come from environment variables, never from the code).",
     "Can be scheduled weekly with Windows Task Scheduler or cron so the report arrives without anyone touching it."]
(HERE / "findings.json").write_text(json.dumps(F))
print("\n".join(F))
