"""
Project 2: Customer Churn Analysis (Python, pandas, scikit-learn)

DEMO PROJECT. The customer data is simulated for a fictional subscription
business, so the project can be shared publicly. The relationships in the
data were designed by me; the analysis below then rediscovers and
quantifies them the same way it would on a real dataset.

Run:  python churn_analysis.py
Output: customers.csv, dashboard.png, findings.txt
"""
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from pathlib import Path
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import train_test_split
from sklearn.metrics import roc_auc_score
from sklearn.preprocessing import StandardScaler

HERE = Path(__file__).parent
rng = np.random.default_rng(7)

# ------------------------------------------------------------ 1. simulate data
N = 5000
contract = rng.choice(["Month-to-month", "1 year", "2 year"], N, p=[0.55, 0.25, 0.20])
tenure = np.where(contract == "Month-to-month", rng.integers(1, 40, N),
         np.where(contract == "1 year", rng.integers(6, 60, N), rng.integers(12, 72, N)))
plan = rng.choice(["Basic", "Standard", "Premium"], N, p=[0.4, 0.4, 0.2])
base = {"Basic": 25, "Standard": 45, "Premium": 80}
monthly = np.array([base[p] for p in plan]) + rng.normal(0, 4, N)
tickets = rng.poisson(np.where(contract == "Month-to-month", 2.2, 1.2))
autopay = rng.choice([0, 1], N, p=[0.45, 0.55])

logit = (-1.0
         + 1.3 * (contract == "Month-to-month")
         - 1.0 * (contract == "2 year")
         - 0.045 * tenure
         + 0.028 * (monthly - 45)
         + 0.32 * tickets
         - 0.6 * autopay)
churned = (rng.random(N) < 1 / (1 + np.exp(-logit))).astype(int)

df = pd.DataFrame({
    "customer_id": [f"C{100000+i}" for i in range(N)],
    "contract": contract, "plan": plan, "tenure_months": tenure,
    "monthly_charge": monthly.round(2), "support_tickets_6m": tickets,
    "autopay": autopay, "churned": churned})
df.to_csv(HERE / "customers.csv", index=False)

# ------------------------------------------------------------ 2. analysis
overall = df.churned.mean()
by_contract = df.groupby("contract").churned.mean().reindex(["Month-to-month", "1 year", "2 year"])
df["tenure_band"] = pd.cut(df.tenure_months, [0, 6, 12, 24, 48, 100],
                           labels=["0-6", "7-12", "13-24", "25-48", "49+"])
by_tenure = df.groupby("tenure_band", observed=True).churned.mean()
df["ticket_band"] = pd.cut(df.support_tickets_6m, [-1, 0, 2, 4, 100],
                           labels=["0", "1-2", "3-4", "5+"])
by_tickets = df.groupby("ticket_band", observed=True).churned.mean()
by_autopay = df.groupby("autopay").churned.mean()
by_plan = df.groupby("plan").churned.mean().reindex(["Basic", "Standard", "Premium"])

# model: which factors matter most?
X = pd.get_dummies(df[["contract", "tenure_months", "monthly_charge",
                       "support_tickets_6m", "autopay"]], columns=["contract"], drop_first=False)
y = df.churned
Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.25, random_state=1, stratify=y)
sc = StandardScaler().fit(Xtr)
model = LogisticRegression(max_iter=1000).fit(sc.transform(Xtr), ytr)
auc = roc_auc_score(yte, model.predict_proba(sc.transform(Xte))[:, 1])
coef = pd.Series(model.coef_[0], index=X.columns).sort_values()
pretty = {"contract_Month-to-month": "Month-to-month contract", "contract_2 year": "2-year contract",
          "contract_1 year": "1-year contract", "tenure_months": "Tenure (months)",
          "monthly_charge": "Monthly charge", "support_tickets_6m": "Support tickets (6m)",
          "autopay": "Autopay enabled"}
coef.index = [pretty[i] for i in coef.index]

# revenue at risk
at_risk = df[(df.contract == "Month-to-month") & (df.support_tickets_6m >= 3) & (df.autopay == 0)]
risk_rate = at_risk.churned.mean()
lost_mrr = df[df.churned == 1].monthly_charge.sum()

lines = [
    f"Customers: {N:,}",
    f"Overall churn rate: {overall:.1%}",
    f"Churn by contract: " + ", ".join(f"{k} {v:.1%}" for k, v in by_contract.items()),
    f"Churn by tenure band (months): " + ", ".join(f"{k} {v:.1%}" for k, v in by_tenure.items()),
    f"Churn by support tickets (6m): " + ", ".join(f"{k} {v:.1%}" for k, v in by_tickets.items()),
    f"Churn with autopay: {by_autopay[1]:.1%} vs without: {by_autopay[0]:.1%}",
    f"Churn by plan: " + ", ".join(f"{k} {v:.1%}" for k, v in by_plan.items()),
    f"High-risk segment (month-to-month, 3+ tickets, no autopay): {len(at_risk):,} customers "
    f"({len(at_risk)/N:.1%}), churn rate {risk_rate:.1%}",
    f"Monthly recurring revenue lost to churned customers: ${lost_mrr:,.0f} "
    f"of ${df.monthly_charge.sum():,.0f} total ({lost_mrr/df.monthly_charge.sum():.1%})",
    f"Logistic regression hold-out ROC AUC: {auc:.2f}",
    "Standardized coefficients (positive = raises churn risk): " +
    ", ".join(f"{k} {v:+.2f}" for k, v in coef.sort_values(ascending=False).items()),
]
(HERE / "findings.txt").write_text("\n".join(lines))
print("\n".join(lines))

# ------------------------------------------------------------ 3. charts
BG, CARD, TXT, MUT = "#0b1020", "#141b30", "#eef2f8", "#8e9bb3"
P, C, G, K, Y = "#7c5cff", "#22d3ee", "#34f5a5", "#ff6b9d", "#ffc857"
plt.rcParams.update({"font.family": "Inter", "text.color": TXT, "axes.labelcolor": MUT,
                     "xtick.color": MUT, "ytick.color": MUT})

def panel(ax, title):
    ax.set_facecolor(CARD)
    for s in ["top", "right"]: ax.spines[s].set_visible(False)
    for s in ["left", "bottom"]: ax.spines[s].set_color("#252e4a")
    ax.set_title(title, loc="left", fontsize=12, fontweight="bold", pad=10)
    ax.grid(axis="y", color="#252e4a", lw=.6); ax.set_axisbelow(True)

def bars(ax, s, color, fmt="{:.0%}"):
    b = ax.bar([str(i) for i in s.index], s.values * 100, color=color, width=.6)
    ax.axhline(overall * 100, color=MUT, ls="--", lw=1)
    for r, v in zip(b, s.values):
        ax.text(r.get_x() + r.get_width()/2, v*100 + 1.2, fmt.format(v), ha="center", fontsize=10)
    ax.set_ylim(0, max(s.values)*100*1.22); ax.set_ylabel("Churn rate (%)")

fig = plt.figure(figsize=(16, 9), facecolor=BG)
gs = fig.add_gridspec(2, 3, hspace=0.5, wspace=0.28, left=0.12, right=0.97, top=0.82, bottom=0.08)
fig.text(0.04, 0.935, "Customer Churn Analysis", fontsize=22, fontweight="bold")
fig.text(0.04, 0.895, f"Demo project with simulated data · {N:,} subscribers · overall churn {overall:.1%} (dashed line) · Python, pandas, scikit-learn",
         fontsize=11, color=MUT)

ax = fig.add_subplot(gs[0, 0]); panel(ax, "Churn by contract type"); bars(ax, by_contract, [K, Y, G])
ax = fig.add_subplot(gs[0, 1]); panel(ax, "Churn by tenure (months)"); bars(ax, by_tenure, C)
ax = fig.add_subplot(gs[0, 2]); panel(ax, "Churn by support tickets (last 6 months)"); bars(ax, by_tickets, P)

ax = fig.add_subplot(gs[1, :2]); panel(ax, "What drives churn? (standardized model coefficients)")
ax.grid(axis="y", visible=False); ax.grid(axis="x", color="#252e4a", lw=.6)
ax.barh(coef.index, coef.values, color=[K if v > 0 else G for v in coef.values], height=.6)
ax.axvline(0, color=MUT, lw=1)
for i, v in enumerate(coef.values):
    ax.text(v + (0.03 if v > 0 else -0.03), i, f"{v:+.2f}", va="center",
            ha="left" if v > 0 else "right", fontsize=10)
lim = abs(coef.values).max() * 1.25; ax.set_xlim(-lim, lim)
ax.set_xlabel("◄ lowers churn risk        raises churn risk ►")

ax = fig.add_subplot(gs[1, 2]); ax.set_facecolor(CARD); ax.set_xticks([]); ax.set_yticks([])
for s in ax.spines.values(): s.set_color("#252e4a")
ax.set_title("Where to act first", loc="left", fontsize=12, fontweight="bold", pad=10)
txt = [(f"{risk_rate:.0%}", K, "churn in the high-risk segment"),
       (f"{len(at_risk)/N:.0%}", Y, "of customers are in it (month-to-month,\n3+ tickets, no autopay)"),
       (f"{auc:.2f}", C, "model ROC AUC on held-out customers")]
for i, (big, col, small) in enumerate(txt):
    y = 0.80 - i * 0.31
    ax.text(0.07, y, big, fontsize=26, fontweight="bold", color=col, transform=ax.transAxes)
    ax.text(0.07, y - 0.04, small, fontsize=10, color=MUT, transform=ax.transAxes, va="top")

fig.savefig(HERE / "dashboard.png", dpi=130, facecolor=BG)
print("saved dashboard.png")
