"""Home / landing page: hero, headline numbers, plant cards, pipeline, animated chart."""
import base64
import html

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from analytics import calculations as c
import common as cm

REPO_URL = "https://github.com/MaestroM1905/industrial-emissions-analytics"
ICONS = {"Tyres": "🛞", "Fertilizer": "🌱", "Aluminium": "✈️", "Textiles": "🧵", "Refining": "🛢️"}

data = cm.get_data()
df = data["df"]                      # the home page always shows the whole dataset
cm.banner(data)

esc = html.escape


def svg_img(svg: str, cls: str, alt: str = "") -> str:
    """Inline <svg> is stripped by st.html's sanitiser, but an SVG embedded as an image survives
    and its internal CSS animations still run."""
    uri = "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf8")).decode("ascii")
    return f'<img class="{cls}" src="{uri}" alt="{esc(alt)}" aria-hidden="true">'
n_readings = len(df)
n_plants = df["plant_id"].nunique()
n_days = (df["timestamp"].max() - df["timestamp"].min()).days + 1
emis_mt = df["emission_kg"].sum() / 1e9
prod_mt = df["production_kg"].sum() / 1e9

# --------------------------------------------------------------------------- styling
CSS = """
<style>
.hx { --ink:#0b1b3a; font-family: inherit; }
.hx * { box-sizing: border-box; }

/* ---------- hero ---------- */
.hx-hero { position:relative; overflow:hidden; border-radius:20px; padding:56px 40px 44px;
  color:#fff; background:linear-gradient(120deg,#0b1b3a,#1d4ed8,#0e7490,#0b1b3a);
  background-size:300% 300%; animation:hx-shift 16s ease infinite; }
.hx-windimg { position:absolute; inset:0; width:100%; height:100%; pointer-events:none; }
.hx-hero-inner { position:relative; z-index:2; max-width:820px; }
.hx-kicker { letter-spacing:.18em; text-transform:uppercase; font-size:.78rem; opacity:.85;
  animation:hx-up .8s ease both; }
.hx-title { font-size:clamp(2rem,4.6vw,3.3rem); line-height:1.08; font-weight:800; margin:10px 0 14px;
  animation:hx-up .9s .1s ease both; }
.hx-sub { font-size:1.08rem; line-height:1.55; opacity:.92; max-width:640px; animation:hx-up 1s .25s ease both; }
.hx-chips { display:flex; flex-wrap:wrap; gap:10px; margin-top:22px; animation:hx-up 1s .4s ease both; }
.hx-chip { background:rgba(255,255,255,.14); border:1px solid rgba(255,255,255,.3); padding:6px 14px;
  border-radius:999px; font-size:.86rem; backdrop-filter:blur(4px); }

/* ---------- KPI strip ---------- */
.hx-kpis { display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:14px; margin:18px 0 6px; }
.hx-kpi { border:1px solid rgba(127,127,127,.28); background:rgba(127,127,127,.07); border-radius:14px;
  padding:16px 18px; animation:hx-up .8s ease both; }
.hx-kpi:nth-child(2){animation-delay:.08s} .hx-kpi:nth-child(3){animation-delay:.16s}
.hx-kpi:nth-child(4){animation-delay:.24s} .hx-kpi:nth-child(5){animation-delay:.32s}
.hx-num { font-size:2rem; font-weight:800; line-height:1.1; color:#2563eb; }
.hx-lab { font-size:.82rem; opacity:.75; margin-top:4px; }

/* ---------- plant cards ---------- */
.hx-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(165px,1fr)); gap:14px; margin:8px 0; }
.hx-card { border:1px solid rgba(127,127,127,.28); background:rgba(127,127,127,.07); border-radius:16px;
  padding:0 0 14px; overflow:hidden; transition:transform .25s ease, box-shadow .25s ease;
  animation:hx-up .8s ease both; }
.hx-card:hover { transform:translateY(-6px); box-shadow:0 14px 28px rgba(0,0,0,.18); }
.hx-bar { height:6px; }
.hx-card-body { padding:14px 16px 0; }
.hx-ico { font-size:1.9rem; display:inline-block; animation:hx-bob 3.2s ease-in-out infinite; }
.hx-name { font-size:1.15rem; font-weight:700; margin-top:4px; }
.hx-ind { font-size:.82rem; opacity:.7; margin-bottom:8px; }
.hx-meta { font-size:.82rem; line-height:1.5; opacity:.88; }
.hx-int { font-size:1.35rem; font-weight:800; margin-top:10px; }
.hx-int small { font-size:.72rem; font-weight:500; opacity:.7; }
.hx-spark { width:100%; height:44px; margin-top:6px; }

/* ---------- pipeline ---------- */
.hx-flow { display:flex; flex-wrap:wrap; align-items:center; justify-content:center; gap:4px; margin:10px 0; }
.hx-step { border-radius:14px; padding:12px 10px; min-width:104px; flex:0 1 120px; color:#0b1b3a;
  background:linear-gradient(135deg,#e0f2fe,#dbeafe); border:1px solid #93c5fd;
  animation:hx-up .8s ease both; text-align:center; }
.hx-step b { display:block; font-size:.95rem; }
.hx-step span { font-size:.75rem; opacity:.8; }
.hx-arrow { flex:1 1 14px; min-width:12px; max-width:48px; height:4px; border-radius:2px;
  background:repeating-linear-gradient(90deg,#3b82f6 0 8px,transparent 8px 16px);
  background-size:16px 4px; animation:hx-march .8s linear infinite; }

/* ---------- findings ---------- */
.hx-find { border-left:5px solid #2563eb; border-radius:10px; padding:14px 18px;
  background:rgba(37,99,235,.08); animation:hx-up .8s ease both; line-height:1.5; }
.hx-find b.big { font-size:1.15rem; }
.hx-foot { font-size:.82rem; opacity:.7; margin-top:14px; }

/* ---------- keyframes ---------- */
@keyframes hx-up   { from{opacity:0; transform:translateY(18px)} to{opacity:1; transform:none} }
@keyframes hx-shift{ 0%{background-position:0% 50%} 50%{background-position:100% 50%} 100%{background-position:0% 50%} }
@keyframes hx-bob  { 0%,100%{transform:translateY(0)} 50%{transform:translateY(-5px)} }
@keyframes hx-march{ to{background-position:16px 0} }

@media (prefers-reduced-motion: reduce) {
  .hx *, .hx-hero { animation:none !important; transition:none !important; }
}
</style>
"""

# ---------------------------------------------------------------- hero + KPI strip
def wind_img():
    """Decorative, wind-themed streamlines (the plants are named after winds)."""
    spec = [(40, 0.55, 9, 0.0), (85, 0.4, 12, 1.2), (130, 0.65, 8, 2.1), (175, 0.35, 14, 0.6),
            (215, 0.5, 10, 1.8), (255, 0.3, 11, 2.7), (300, 0.45, 9, 0.9)]
    paths = []
    for y, op, dur, delay in spec:
        d = f"M-60 {y} C 200 {y - 55}, 380 {y + 55}, 620 {y} S 1000 {y - 60}, 1260 {y + 10}"
        paths.append(f'<path d="{d}" style="opacity:{op};animation-duration:{dur}s;animation-delay:-{delay * 3}s"/>')
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 340" preserveAspectRatio="none">'
           '<style>path{fill:none;stroke:#fff;stroke-width:2.2;stroke-linecap:round;stroke-dasharray:140 900;'
           'animation-name:f;animation-timing-function:linear;animation-iteration-count:infinite}'
           '@keyframes f{from{stroke-dashoffset:1040}to{stroke-dashoffset:0}}'
           '@media (prefers-reduced-motion:reduce){path{animation:none}}</style>'
           + "".join(paths) + "</svg>")
    return svg_img(svg, "hx-windimg")


def kpi(value, label, decimals=0, suffix=""):
    final = f"{value:,.{decimals}f}{suffix}"
    return (f'<div class="hx-kpi"><div class="hx-num" data-target="{value}" data-dec="{decimals}" '
            f'data-suffix="{esc(suffix)}">{final}</div><div class="hx-lab">{esc(label)}</div></div>')


COUNT_JS = """
<script>
(function () {
  try {
    var els = document.querySelectorAll('.hx-num[data-target]');
    var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (reduce) return;
    els.forEach(function (el) {
      var target = parseFloat(el.dataset.target), dec = parseInt(el.dataset.dec || '0', 10),
          suf = el.dataset.suffix || '', t0 = null, dur = 1700;
      function fmt(v) { return v.toLocaleString('en-US', {minimumFractionDigits: dec, maximumFractionDigits: dec}) + suf; }
      function step(ts) {
        if (t0 === null) t0 = ts;
        var p = Math.min((ts - t0) / dur, 1), e = 1 - Math.pow(1 - p, 3);
        el.textContent = fmt(target * e);
        if (p < 1) requestAnimationFrame(step); else el.textContent = fmt(target);
      }
      el.textContent = fmt(0);
      requestAnimationFrame(step);
    });
  } catch (e) { /* the static final values stay in place */ }
})();
</script>
"""

hero = f"""
<div class="hx">
  <div class="hx-hero">
    {wind_img()}
    <div class="hx-hero-inner">
      <div class="hx-kicker">Synthetic data · Neo4j graph · Streamlit</div>
      <div class="hx-title">Industrial Production &amp; Emissions Analytics</div>
      <div class="hx-sub">Five simulated plants, a reading every two hours. See how much CO₂e each
        plant emits per tonne of product, whether a change is real or just a product switch,
        and which intervals look unusual.</div>
      <div class="hx-chips">
        <span class="hx-chip">🏭 {n_plants} plants</span>
        <span class="hx-chip">🕑 2-hour readings</span>
        <span class="hx-chip">🕸️ graph database</span>
        <span class="hx-chip">🧪 tested analytics</span>
      </div>
    </div>
  </div>
  <div class="hx-kpis">
    {kpi(n_readings, "readings")}
    {kpi(n_plants, "plants")}
    {kpi(n_days, "days of data")}
    {kpi(emis_mt, "million tonnes CO₂e", 2)}
    {kpi(prod_mt, "million tonnes produced", 2)}
  </div>
</div>
"""
st.html(CSS + hero + COUNT_JS, unsafe_allow_javascript=True)

# ----------------------------------------------------------------------- plant cards
st.markdown("### Meet the plants")


def spark_svg(values, color, w=200, h=44, pad=4):
    vals = [v for v in values if pd.notna(v)]
    if len(vals) < 2:
        return ""
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1.0
    pts = [(pad + i * (w - 2 * pad) / (len(vals) - 1), h - pad - (v - lo) / span * (h - 2 * pad))
           for i, v in enumerate(vals)]
    length = sum(((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5 for (x1, y1), (x2, y2) in zip(pts, pts[1:])) + 2
    poly = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" preserveAspectRatio="none">'
           f'<style>polyline{{fill:none;stroke:{color};stroke-width:2.4;stroke-linecap:round;stroke-linejoin:round;'
           f'stroke-dasharray:{length:.0f};stroke-dashoffset:{length:.0f};animation:d 2.4s .4s ease forwards}}'
           f'@keyframes d{{to{{stroke-dashoffset:0}}}}'
           f'@media (prefers-reduced-motion:reduce){{polyline{{animation:none;stroke-dashoffset:0}}}}</style>'
           f'<polyline points="{poly}"/></svg>')
    return svg_img(svg, "hx-spark")


daily = c.rolling_intensity(c.aggregate(df, "daily"), 14)
cards = []
for i, row in enumerate(data["plants"].sort_values("plant_id").itertuples()):
    color = data["colors"].get(row.plant_name, "#2563eb")
    sub = daily[daily["plant_id"] == row.plant_id].dropna(subset=["rolling_intensity"])
    series = sub["rolling_intensity"].tolist()[::3]
    total = df[df["plant_id"] == row.plant_id]
    intensity = total["emission_kg"].sum() / total["production_kg"].sum()
    cards.append(f"""
    <div class="hx-card" style="animation-delay:{0.1 * i:.1f}s">
      <div class="hx-bar" style="background:{color}"></div>
      <div class="hx-card-body">
        <div class="hx-ico" style="animation-delay:-{i * 0.6:.1f}s">{ICONS.get(row.industry, "🏭")}</div>
        <div class="hx-name">{esc(row.plant_name)}</div>
        <div class="hx-ind">{esc(row.industry)}</div>
        <div class="hx-meta">{esc(' · '.join(row.products))}<br>{len(row.units)} production units</div>
        <div class="hx-int" style="color:{color}">{intensity:,.2f} <small>kg CO₂e / kg</small></div>
        {spark_svg(series, color)}
      </div>
    </div>""")
st.html(f'<div class="hx"><div class="hx-grid">{"".join(cards)}</div>'
        f'<div class="hx-foot">Sparklines show 14-day rolling emission intensity. Industries differ widely, '
        f'so plants are compared with their own baseline, not with each other.</div></div>')

# ------------------------------------------------------------------- animated chart
st.markdown("### Emissions build-up")
st.caption("Press ▶ to replay how each plant's cumulative emissions grew week by week. "
           "Drag the slider to jump to any week.")

wk = c.aggregate(df, "weekly")
cum = (wk.pivot(index="period_start", columns="plant_id", values="emission_kg")
         .sort_index().fillna(0).cumsum() / 1e6)                      # kilotonnes CO2e
order = sorted(cum.columns, key=lambda p: cum[p].iloc[-1])
labels = [data["names"][p] for p in order]
colors = [data["colors"][data["names"][p]] for p in order]
weeks = [d.strftime("%d %b %Y") for d in cum.index]


def bar_frame(i):
    vals = [float(cum[p].iloc[i]) for p in order]
    return go.Bar(x=vals, y=labels, orientation="h", marker_color=colors,
                  text=[f"{v:,.0f} kt" for v in vals], textposition="outside", cliponaxis=False)


frames = [go.Frame(data=[bar_frame(i)], name=weeks[i]) for i in range(len(weeks))]
last = len(weeks) - 1
fig = go.Figure(data=[bar_frame(last)], frames=frames)
fig.update_layout(
    height=410, margin=dict(l=10, r=40, t=10, b=70), showlegend=False,
    xaxis=dict(range=[0, float(cum.iloc[-1].max()) * 1.2], title="Cumulative emissions (kt CO₂e)"),
    yaxis=dict(title=""),
    updatemenus=[dict(type="buttons", direction="left", x=0.0, y=-0.27, xanchor="left", showactive=False,
                      buttons=[dict(label="▶ Play", method="animate",
                                    args=[None, dict(frame=dict(duration=140, redraw=True), fromcurrent=False,
                                                     transition=dict(duration=120))]),
                               dict(label="❚❚ Pause", method="animate",
                                    args=[[None], dict(frame=dict(duration=0, redraw=False), mode="immediate")])])],
    sliders=[dict(active=last, x=0.18, y=-0.2, len=0.82, pad=dict(t=0, b=0),
                  currentvalue=dict(prefix="Week starting ", font=dict(size=12, color="#6b7280")),
                  font=dict(size=9, color="rgba(0,0,0,0)"),
                  steps=[dict(label=weeks[i], method="animate", args=[[weeks[i]],
                              dict(mode="immediate", frame=dict(duration=0, redraw=True),
                                   transition=dict(duration=0))]) for i in range(len(weeks))])])
st.plotly_chart(fig, width="stretch")

# -------------------------------------------------------------------------- pipeline
st.markdown("### How it fits together")
steps = [("🐍", "Generator", "synthetic readings"), ("📄", "CSV files", "validated data"),
         ("📥", "Loader", "idempotent MERGE"), ("🕸️", "AuraDB", "Neo4j graph"),
         ("🧮", "Analytics", "pandas, tested"), ("📊", "Dashboard", "Streamlit")]
parts = []
for i, (ico, name, cap) in enumerate(steps):
    if i:
        parts.append('<div class="hx-arrow"></div>')
    parts.append(f'<div class="hx-step" style="animation-delay:{0.12 * i:.2f}s">{ico}<b>{name}</b><span>{cap}</span></div>')
st.html(f'<div class="hx"><div class="hx-flow">{"".join(parts)}</div></div>')

# -------------------------------------------------------------------------- findings
st.markdown("### What the data shows")
finds = []
try:
    mix = c.mix_adjusted_intensity(df, "monthly")
    mix = mix[mix["complete"]].sort_values(["plant_id", "period_start"])
    g = mix.groupby("plant_id")
    first, lastm = g.first(), g.last()
    raw = (lastm["emission_intensity"] / first["emission_intensity"] - 1) * 100
    adj = (lastm["mix_adjusted_intensity"] / first["mix_adjusted_intensity"] - 1) * 100
    p1 = (raw - adj).abs().idxmax()
    p2 = adj.abs().idxmax()
    n1, n2 = data["names"][p1], data["names"][p2]
    finds.append(f'<div class="hx-find"><b class="big">A trend that was only product mix</b><br>'
                 f'{esc(n1)}’s raw intensity moved <b>{raw[p1]:+.1f}%</b> between the first and last complete '
                 f'month. With the product mix held constant it moved <b>{adj[p1]:+.1f}%</b>.</div>')
    finds.append(f'<div class="hx-find" style="animation-delay:.12s"><b class="big">A change that was real</b><br>'
                 f'{esc(n2)}’s intensity is up <b>{adj[p2]:+.1f}%</b> even with product mix held constant.</div>')
except Exception:
    pass
finds.append('<div class="hx-find" style="animation-delay:.24s"><b class="big">Detection depends on how subtle the '
             'problem is</b><br>Large spikes are easy to find. Small ones trade missed events against false alarms. '
             'The stress test on the Anomalies page shows how.</div>')
st.html(f'<div class="hx" style="display:grid;gap:12px">{"".join(finds)}</div>')

# ------------------------------------------------------------------------- navigation
st.markdown("### Explore")
nav = [("views/overview.py", "Overview", ":material/dashboard:", "Totals and trends per plant"),
       ("views/intensity.py", "Emission intensity", ":material/show_chart:", "Raw vs. mix-adjusted"),
       ("views/comparative.py", "Comparative analysis", ":material/compare_arrows:", "Plants vs. own baseline"),
       ("views/anomalies.py", "Anomalies", ":material/warning:", "Detector and stress test"),
       ("views/graph_explorer.py", "Graph explorer", ":material/hub:", "The graph behind it")]
cols = st.columns(len(nav))
for col, (page, label, icon, cap) in zip(cols, nav):
    with col:
        st.page_link(page, label=label, icon=icon, width="stretch")
        st.caption(cap)

st.html(f'<div class="hx"><div class="hx-foot">All data is <b>synthetic</b> and illustrative; it does not describe any real '
        f'facility. Source: {esc(data["source"])} · '
        f'<a href="{REPO_URL}" target="_blank" rel="noopener">View the code on GitHub</a></div></div>')
