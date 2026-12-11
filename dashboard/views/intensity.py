import plotly.express as px
import streamlit as st

from analytics import calculations as c
import common as cm

data = cm.get_data()
df = cm.filtered()

st.title("Emission intensity")
cm.intensity_help()
cm.banner(data)
if df.empty:
    st.warning("No data for the selected filters.")
    st.stop()

# ------------------------------------------------------------------ trend per plant
c1, c2 = st.columns([2, 3])
period = c1.radio("Period", ["daily", "weekly", "monthly"], horizontal=True, key="int_period")
partial = c2.checkbox("Show partial periods", value=False, key="int_partial")

agg = cm.with_names(c.aggregate(df, period), data)
if period == "daily":
    agg = cm.with_names(c.rolling_intensity(agg, 7), data)
if not partial:
    agg = agg[agg["complete"]]

n = agg["plant_name"].nunique()
if period == "daily":
    long = agg.melt(id_vars=["plant_name", "period_start"],
                    value_vars=["emission_intensity", "rolling_intensity"],
                    var_name="Series", value_name="value")
    long["Series"] = long["Series"].map({"emission_intensity": "Daily", "rolling_intensity": "7-day rolling"})
    fig = px.line(long, x="period_start", y="value", color="Series", facet_row="plant_name",
                  color_discrete_map={"Daily": "#9ca3af", "7-day rolling": "#dc2626"},
                  labels={"value": "kg CO₂e / kg", "period_start": ""})
else:
    fig = px.line(agg, x="period_start", y="emission_intensity", facet_row="plant_name",
                  color="plant_name", color_discrete_map=data["colors"], markers=True,
                  labels={"emission_intensity": "kg CO₂e / kg", "period_start": ""})
    fig.update_layout(showlegend=False)
fig.update_yaxes(matches=None)                       # each plant keeps its own scale
fig.for_each_annotation(lambda a: a.update(text=a.text.split("=")[-1]))
fig.update_layout(height=230 * n + 80, margin=dict(t=20), legend_title_text="")
st.plotly_chart(fig, width="stretch")
st.caption("Each plant has its own y-axis because the industries differ widely "
           "(e.g. aluminium smelting vs. refining).")

# --------------------------------------------------------------------- product view
st.divider()
st.subheader("Is it the plant, or the product mix?")
st.write("A plant that switches between products with different emission factors will see its "
         "intensity move even if nothing about its efficiency changed. The **mix-adjusted** line "
         "weights each product by its share of production over the whole period, so only genuine "
         "changes remain.")

plants = sorted(df["plant_id"].unique())
pid = st.selectbox("Plant", plants, format_func=lambda p: f"{data['names'][p]} · {data['industries'][p]}")
sub = df[df["plant_id"] == pid]

mix = c.mix_adjusted_intensity(sub, "monthly")
mix = mix[mix["complete"]].rename(columns={"emission_intensity": "Raw intensity",
                                           "mix_adjusted_intensity": "Mix-adjusted"})
if mix.empty:
    st.info("Select a date range with at least one complete calendar month.")
else:
    m_long = mix.melt(id_vars="period_start", value_vars=["Raw intensity", "Mix-adjusted"],
                      var_name="Series", value_name="kg CO₂e / kg")
    left, right = st.columns(2)
    f1 = px.line(m_long, x="period_start", y="kg CO₂e / kg", color="Series", markers=True,
                 color_discrete_map={"Raw intensity": "#9ca3af", "Mix-adjusted": "#2563eb"},
                 title="Monthly intensity: raw vs. mix-adjusted")
    f1.update_layout(height=360, xaxis_title="", legend_title_text="")
    left.plotly_chart(f1, width="stretch")

    s = sub.assign(month=sub["timestamp"].dt.strftime("%Y-%m"))
    share = (s.groupby(["month", "product_name"])["production_kg"].sum().reset_index())
    share["share"] = share["production_kg"] / share.groupby("month")["production_kg"].transform("sum")
    f2 = px.bar(share, x="month", y="share", color="product_name", title="Product mix by month",
                labels={"share": "Share of production", "month": "", "product_name": "Product"})
    f2.update_layout(height=360, yaxis_tickformat=".0%", legend_title_text="")
    right.plotly_chart(f2, width="stretch")

    first, last = mix.iloc[0], mix.iloc[-1]
    raw_chg = (last["Raw intensity"] / first["Raw intensity"] - 1) * 100
    adj_chg = (last["Mix-adjusted"] / first["Mix-adjusted"] - 1) * 100
    st.info(f"**{data['names'][pid]}**: raw intensity changed **{raw_chg:+.1f}%** between the first and "
            f"last complete month; with product mix held constant the change is **{adj_chg:+.1f}%**.")

pp = (sub.groupby("product_name").agg(production=("production_kg", "sum"), emissions=("emission_kg", "sum"))
         .assign(**{"Intensity (kg/kg)": lambda d: (d.emissions / d.production).round(3),
                    "Production (t)": lambda d: (d.production / 1000).round(0)})
         .reset_index().rename(columns={"product_name": "Product"}))
st.dataframe(pp[["Product", "Production (t)", "Intensity (kg/kg)"]], width="stretch", hide_index=True)
