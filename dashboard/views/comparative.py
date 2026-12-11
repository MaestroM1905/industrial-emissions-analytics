import plotly.express as px
import streamlit as st

from analytics import calculations as c
import common as cm

data = cm.get_data()
df = cm.filtered()

st.title("Comparative analysis")
cm.banner(data)
if df.empty:
    st.warning("No data for the selected filters.")
    st.stop()

# ----------------------------------------------------- change vs each plant's own baseline
st.subheader("Intensity change vs. each plant's own baseline")
st.write("Plants in different industries cannot be compared on absolute intensity, so each plant is "
         "compared with **itself**: the percentage change from its first complete month.")
adj = st.toggle("Hold product mix constant", value=True,
                help="Removes movement caused only by switching between products")
m = c.mix_adjusted_intensity(df, "monthly")
m = m[m["complete"]].sort_values(["plant_id", "period_start"])
col = "mix_adjusted_intensity" if adj else "emission_intensity"
if m.empty:
    st.info("Select a range with at least one complete calendar month.")
else:
    m["pct"] = (m[col] / m.groupby("plant_id")[col].transform("first") - 1) * 100
    m = cm.with_names(m, data)
    fig = px.line(m, x="period_start", y="pct", color="plant_name", markers=True,
                  color_discrete_map=data["colors"],
                  labels={"pct": "% change vs. first month", "period_start": "", "plant_name": "Plant"})
    fig.add_hline(y=0, line_dash="dot", line_color="#6b7280")
    fig.update_layout(height=400, legend_title_text="", margin=dict(t=10))
    st.plotly_chart(fig, width="stretch")

# ------------------------------------------------------------------- emissions share
st.divider()
st.subheader("Where do the emissions come from?")
tot = (df.groupby("plant_id")["emission_kg"].sum() / 1000).rename("tonnes").reset_index()
tot = cm.with_names(tot, data)
tot["share"] = tot["tonnes"] / tot["tonnes"].sum()
tot = tot.sort_values("tonnes")
fig = px.bar(tot, x="tonnes", y="plant_name", orientation="h", color="plant_name",
             color_discrete_map=data["colors"], text=tot["share"].map("{:.1%}".format),
             labels={"tonnes": "Emissions (t CO₂e)", "plant_name": ""})
fig.update_layout(height=300, showlegend=False, margin=dict(t=10))
st.plotly_chart(fig, width="stretch")

# -------------------------------------------------------------------- relationships
st.divider()
st.subheader("Production vs. emissions")
st.caption("Running intervals only. Part of each plant's emissions is fixed (it does not scale with "
           "output), so correlations are moderate rather than close to 1.")
pid = st.selectbox("Plant", sorted(df["plant_id"].unique()),
                   format_func=lambda p: f"{data['names'][p]} · {data['industries'][p]}")
sub = df[(df["plant_id"] == pid) & (df["production_kg"] > 0)]
fig = px.scatter(sub, x=sub["production_kg"] / 1000, y=sub["emission_kg"] / 1000, color="product_name",
                 opacity=0.55, labels={"x": "Production per interval (t)", "y": "Emissions per interval (t CO₂e)",
                                       "product_name": "Product"})
fig.update_layout(height=420, legend_title_text="", margin=dict(t=10))
st.plotly_chart(fig, width="stretch")

r1 = c.correlation(df, "production_kg", "emission_kg").rename(columns={"pearson_r": "Production ↔ emissions"})
r2 = c.correlation(df, "process_temp_c", "emission_intensity").rename(columns={"pearson_r": "Process temp ↔ intensity"})
tbl = r1[["plant_id", "Production ↔ emissions", "n"]].merge(r2[["plant_id", "Process temp ↔ intensity"]], on="plant_id")
tbl.insert(0, "Plant", tbl["plant_id"].map(data["names"]))
st.dataframe(tbl.drop(columns="plant_id").round(3).rename(columns={"n": "Intervals"}),
             width="stretch", hide_index=True)
st.caption("Pearson correlation coefficient r. Correlation does not imply causation.")
