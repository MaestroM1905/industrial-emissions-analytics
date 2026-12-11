import plotly.express as px
import streamlit as st

from analytics import calculations as c
import common as cm

data = cm.get_data()
df = cm.filtered()

st.title("Industrial Production & Emissions Analytics")
st.caption("Five simulated plants · 2-hour readings · production and CO₂e emissions")
cm.banner(data)
if df.empty:
    st.warning("No data for the selected filters.")
    st.stop()

running = (df["production_kg"] > 0).mean()
k = st.columns(4)
k[0].metric("Production", f"{df.production_kg.sum() / 1000:,.0f} t")
k[1].metric("Emissions", f"{df.emission_kg.sum() / 1000:,.0f} t CO₂e")
k[2].metric("Running time", f"{running:.1%}", help="Share of 2-hour intervals with production > 0")
k[3].metric("Readings", f"{len(df):,}")
st.caption("A combined intensity is not shown on purpose: the plants make different products, "
           "so a single blended figure would not mean anything. See *Emission intensity*.")

st.subheader("Trend")
left, mid, right = st.columns([2, 2, 3])
period = left.radio("Period", ["daily", "weekly", "monthly"], horizontal=True)
metric = mid.radio("Measure", ["Emissions", "Production"], horizontal=True)
opts = right.columns(2)
log = opts[0].checkbox("Log scale", value=True, help="Plants differ by orders of magnitude")
partial = opts[1].checkbox("Show partial periods", value=False)

agg = cm.with_names(c.aggregate(df, period), data)
if not partial:
    agg = agg[agg["complete"]]
col = "emission_kg" if metric == "Emissions" else "production_kg"
agg["tonnes"] = agg[col] / 1000
fig = px.line(agg, x="period_start", y="tonnes", color="plant_name",
              color_discrete_map=data["colors"], markers=period != "daily",
              labels={"tonnes": f"{metric} (t{' CO₂e' if metric == 'Emissions' else ''})",
                      "period_start": "", "plant_name": "Plant"})
if log:
    fig.update_yaxes(type="log")
fig.update_layout(height=420, legend_title_text="", margin=dict(t=10))
st.plotly_chart(fig, width="stretch")

st.subheader("Plant summary")
g = df.groupby("plant_id").agg(production=("production_kg", "sum"), emissions=("emission_kg", "sum"),
                               stopped=("production_kg", lambda s: int((s == 0).sum())),
                               readings=("reading_id", "count"))
g["Plant"] = g.index.map(data["names"])
g["Industry"] = g.index.map(data["industries"])
g["Production (t)"] = (g.production / 1000).round(0)
g["Emissions (t CO₂e)"] = (g.emissions / 1000).round(0)
g["Intensity (kg/kg)"] = (g.emissions / g.production).round(3)
g["Running time"] = (1 - g.stopped / g.readings).map("{:.1%}".format)
st.dataframe(g[["Plant", "Industry", "Production (t)", "Emissions (t CO₂e)", "Intensity (kg/kg)",
                "Running time"]], width="stretch", hide_index=True)
cm.intensity_help()
