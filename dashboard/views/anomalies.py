import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from analytics import calculations as c
import common as cm

data = cm.get_data()
df = cm.filtered()

st.title("Anomalies")
cm.banner(data)
if df.empty:
    st.warning("No data for the selected filters.")
    st.stop()

st.write("Intervals are flagged when their emission intensity is more than *k* standard deviations "
         "from the mean of the **same plant and product**. Stopped intervals are never flagged. "
         "This is a baseline statistical method; no machine learning is used.")
k = st.slider("Z-score threshold (k)", 2.0, 5.0, 3.0, 0.1)
f = c.zscore_anomalies(df, threshold=k)
flags = f[f["is_anomaly"]]

m = st.columns(3)
m[0].metric("Flagged intervals", f"{len(flags):,}")
m[1].metric("Share of readings", f"{len(flags) / max(f['emission_intensity'].notna().sum(), 1):.2%}")
m[2].metric("Plants affected", flags["plant_id"].nunique())

pid = st.selectbox("Plant", sorted(df["plant_id"].unique()),
                   format_func=lambda p: f"{data['names'][p]} · {data['industries'][p]}")
sub = f[f["plant_id"] == pid]
hit = sub[sub["is_anomaly"]]
fig = go.Figure()
fig.add_trace(go.Scatter(x=sub["timestamp"], y=sub["emission_intensity"], mode="lines",
                         name="Intensity", line=dict(color="#9ca3af", width=1)))
fig.add_trace(go.Scatter(x=hit["timestamp"], y=hit["emission_intensity"], mode="markers",
                         name="Flagged", marker=dict(color="#dc2626", size=9)))
fig.update_layout(height=380, yaxis_title="kg CO₂e / kg", margin=dict(t=10), legend_orientation="h")
st.plotly_chart(fig, width="stretch")

st.subheader("Flagged intervals")
if flags.empty:
    st.info("Nothing flagged at this threshold.")
else:
    t = flags.assign(Plant=flags["plant_id"].map(data["names"]),
                     **{"Time (UTC)": flags["timestamp"].dt.strftime("%Y-%m-%d %H:%M"),
                        "Production (t)": (flags["production_kg"] / 1000).round(1),
                        "Emissions (t)": (flags["emission_kg"] / 1000).round(1),
                        "Intensity": flags["emission_intensity"].round(3),
                        "Z-score": flags["z_score"].round(2)})
    t = t.reindex(t["z_score"].abs().sort_values(ascending=False).index)
    st.dataframe(t[["Plant", "Time (UTC)", "product_name", "Production (t)", "Emissions (t)",
                    "Intensity", "Z-score"]].rename(columns={"product_name": "Product"}).head(300),
                 width="stretch", hide_index=True)

# ------------------------------------------------------------------------ benchmark
st.divider()
st.subheader("How well does it work?")
events = cm.load_events()
if events is None:
    st.info("Ground-truth events file not found, so detection quality cannot be measured.")
else:
    st.write("The data generator recorded where it injected emission spikes, so the detector can be "
             "scored against the truth. (This is only possible because the data is synthetic.)")
    lo, hi = df["timestamp"].min(), df["timestamp"].max()
    ev = events[events["event_type"] == "emission_spike"].copy()
    ev["start"] = pd.to_datetime(ev["start"], utc=True)
    ev["end"] = pd.to_datetime(ev["end"], utc=True)
    ev = ev[ev["plant_id"].isin(df["plant_id"].unique()) & (ev["start"] >= lo) & (ev["end"] <= hi)]
    r = c.evaluate_against_events(f, ev)
    b = st.columns(4)
    b[0].metric("Injected spikes", r["events"])
    b[1].metric("Found (recall)", f"{r['recall']:.0%}" if r["events"] else "n/a")
    b[2].metric("Flagged", r["flagged"])
    b[3].metric("Correct flags (precision)", f"{r['precision']:.0%}" if r["flagged"] else "n/a")
    st.caption("The generator's spikes are large (1.5–2.2× normal) against about 1.5% normal noise, "
               "so this is an easy test. The stress test below uses much smaller spikes.")

    with st.expander("Stress test: subtle spikes (+10% to +100%)"):
        st.write("Random extra spikes are injected into a copy of the data (the generator's own spikes "
                 "are removed first) and the detector is scored at each threshold.")
        if st.button("Run stress test"):
            res = cm.run_stress_test(data["df"], events)
            cols = st.columns(2)
            for col, key, title in ((cols[0], "recall", "Recall (spikes found)"),
                                    (cols[1], "precision", "Precision (flags that were real)")):
                piv = res.pivot(index="magnitude", columns="threshold", values=key)
                piv.index = [f"+{(x - 1) * 100:.0f}%" for x in piv.index]
                fig = px.imshow(piv, text_auto=".0%", zmin=0, zmax=1, aspect="auto",
                                color_continuous_scale="Blues", title=title,
                                labels={"x": "Threshold k", "y": "Spike size"})
                fig.update_layout(height=320, coloraxis_showscale=False)
                col.plotly_chart(fig, width="stretch")
            st.caption("A lower threshold finds more small spikes but raises false alarms. "
                       "The right setting depends on the cost of a missed event vs. a false alarm.")
