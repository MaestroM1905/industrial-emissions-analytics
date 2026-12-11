import streamlit as st

import common as cm

data = cm.get_data()
df = cm.filtered()
plants = data["plants"]

st.title("Graph explorer")
st.write("The data is stored as a graph in Neo4j. Plants own production units and make products; "
         "every 2-hour reading belongs to a plant and records which product was being made.")
cm.banner(data)


def q(s):
    return '"' + str(s).replace('"', "'") + '"'


counts = data["df"].groupby("plant_id").size()
dot = ['digraph G { rankdir=LR; bgcolor="transparent"; nodesep=0.25; ranksep=1.1;',
       'node [fontname="Helvetica", fontsize=11, style="filled,rounded", shape=box, color="#94a3b8"];',
       'edge [fontname="Helvetica", fontsize=9, color="#94a3b8", fontcolor="#64748b"];']
for i, p in enumerate(plants.itertuples()):
    pid = f"P{i}"
    color = data["colors"].get(p.plant_name, "#2563eb")
    dot.append(f'{pid} [label={q(p.plant_name + chr(10) + p.industry)}, fillcolor={q(color)}, '
               f'fontcolor="white", color={q(color)}];')
    for j, u in enumerate(p.units):
        dot.append(f'U{i}_{j} [label={q(u)}, fillcolor="#e0f2fe", fontcolor="#0c4a6e"];')
        dot.append(f'{pid} -> U{i}_{j} [label="HAS_UNIT"];')
    for j, pr in enumerate(p.products):
        dot.append(f'R{i}_{j} [label={q(pr)}, shape=ellipse, fillcolor="#dcfce7", fontcolor="#14532d"];')
        dot.append(f'{pid} -> R{i}_{j} [label="PRODUCES"];')
    dot.append(f'D{i} [label={q(format(int(counts.get(p.plant_id, 0)), ",") + " readings")}, '
               f'shape=note, fillcolor="#fef9c3", fontcolor="#713f12"];')
    dot.append(f'{pid} -> D{i} [label="HAS_READING"];')
dot.append("}")

tab1, tab2, tab3 = st.tabs(["Graph model", "Sample readings", "Query it yourself"])
with tab1:
    st.graphviz_chart("\n".join(dot), width="stretch")
    st.caption("Each reading also links to the product it made (OF_PRODUCT). "
               "Readings are shown as one count per plant to keep the picture readable.")
with tab2:
    if df.empty:
        st.warning("No data for the selected filters.")
    else:
        pid = st.selectbox("Plant", sorted(df["plant_id"].unique()),
                           format_func=lambda p: f"{data['names'][p]} · {data['industries'][p]}")
        s = df[df["plant_id"] == pid].sort_values("timestamp").head(24)
        view = s.assign(**{"Time (UTC)": s["timestamp"].dt.strftime("%Y-%m-%d %H:%M"),
                           "Production (kg)": s["production_kg"], "Emissions (kg)": s["emission_kg"],
                           "Intensity": s["emission_intensity"].round(4)})
        st.dataframe(view[["reading_id", "Time (UTC)", "product_name", "Production (kg)",
                           "Emissions (kg)", "Intensity", "process_temp_c"]]
                     .rename(columns={"product_name": "Product", "process_temp_c": "Temp (°C)"}),
                     width="stretch", hide_index=True)
with tab3:
    st.write("Paste these into the Query tool of your Neo4j Aura console and switch to the Graph view.")
    st.code("CALL db.schema.visualization()", language="cypher")
    st.code("MATCH (p:Plant)-[r:HAS_UNIT|PRODUCES]->(x)\nRETURN p, r, x", language="cypher")
    st.code("MATCH (p:Plant {plant_id: 'SIR'})-[h:HAS_READING]->(r:ProductionReading)"
            "-[o:OF_PRODUCT]->(pr:Product)\nRETURN p, h, r, o, pr\nLIMIT 25", language="cypher")
    st.code("// Emission intensity per plant, calculated from totals\n"
            "MATCH (p:Plant)-[:HAS_READING]->(r:ProductionReading)\n"
            "RETURN p.name AS plant,\n"
            "       sum(r.emission_kg) / sum(r.production_kg) AS intensity\n"
            "ORDER BY intensity DESC", language="cypher")
