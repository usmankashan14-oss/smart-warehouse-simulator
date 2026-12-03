"""Smart Warehouse Robot Simulator - Streamlit dashboard.   Run: streamlit run app.py"""
from dataclasses import replace

import pandas as pd
import plotly.express as px
import streamlit as st

from animation import build_animation
from simulation import MAX_ROBOTS, STRATEGIES, Config, fleet_experiment, simulate

st.set_page_config(page_title="Smart Warehouse Simulator", page_icon="🤖", layout="wide")
st.markdown("""<style>
.block-container{padding-top:4rem;max-width:1350px}
.hero{padding:22px 28px;border-radius:18px;margin-bottom:16px;border:1px solid #14532d;
 background:linear-gradient(110deg,#000,#052e16 50%,#064e3b,#000);background-size:300% 100%;
 animation:flow 12s ease infinite;box-shadow:0 0 35px #22ff8822}
@keyframes flow{0%,100%{background-position:0 50%}50%{background-position:100% 50%}}
.hero h1{margin:0;padding:0;font-size:2rem;text-shadow:0 0 22px #22ff88}.hero p{margin:6px 0 0;color:#86efac}
[data-testid="stMetric"]{background:linear-gradient(160deg,#06140b,#020a05);border:1px solid #14532d;
 border-radius:14px;padding:14px 16px;transition:.25s}
[data-testid="stMetric"]:hover{transform:translateY(-3px);box-shadow:0 0 22px #22ff8844;border-color:#22ff88}
</style>
<div class="hero"><h1>🤖 Smart Warehouse Robot Simulator</h1>
<p>Autonomous fleet · collision-free routing · live 2.5D visualisation · Modeling &amp; Simulation project</p></div>""",
            unsafe_allow_html=True)

COLOR = {"FIFO": "#d9f99d", "Smart (Shortest Job)": "#16a34a"}
SCENARIOS = {  # name: (robots, orders per minute)
    "Normal day": (5, 6), "Sale rush (many orders)": (5, 16),
    "Small fleet": (2, 6), "Large fleet": (10, 6), "Sale rush + large fleet": (10, 16)}


def show(fig, height=360):
    fig.update_layout(template="plotly_dark", height=height, paper_bgcolor="rgba(0,0,0,0)",
                      plot_bgcolor="rgba(0,0,0,0)", margin=dict(l=10, r=10, t=50, b=10),
                      legend=dict(title=None, orientation="h", y=-0.22))
    fig.update_xaxes(gridcolor="#12351f")
    fig.update_yaxes(gridcolor="#12351f")
    st.plotly_chart(fig, theme=None)


with st.sidebar:
    st.header("⚙️ Control Center")
    scenario = st.selectbox("Scenario preset", list(SCENARIOS))
    preset_robots, preset_rate = SCENARIOS[scenario]
    with st.form("params"):
        robots = st.slider("🤖 Robots", 1, MAX_ROBOTS, preset_robots, key=f"r_{scenario}")
        rate = st.slider("📦 Orders per minute", 1, 30, preset_rate, key=f"o_{scenario}")
        strategy = st.radio("🧠 Strategy shown live", STRATEGIES, index=1)
        minutes = st.slider("⏱ Duration (minutes)", 3, 20, 10)
        stations = st.slider("🏁 Packing stations", 1, 4, 3)
        racks = st.slider("🗄 Rack columns", 4, 8, 6)
        pick = st.slider("Pick time (s)", 1, 10, 3)
        drop = st.slider("Drop time (s)", 1, 10, 3)
        express = st.slider("★ Express orders (%)", 0, 50, 15)
        battery = st.slider("🔋 Battery range (cells)", 150, 800, 300, 50)
        charge_rate = st.slider("⚡ Charging speed (cells/s)", 2, 20, 8)
        seed = st.number_input("Random seed", 0, 9999, 7)
        run = st.form_submit_button("🚀 Launch simulation", type="primary", width="stretch")

cfg = Config(robots=robots, order_rate=rate, duration=minutes * 60, stations=stations,
             rack_columns=racks, pick_time=pick, drop_time=drop, seed=int(seed),
             express_share=express / 100, battery=battery, charge_rate=charge_rate)
if run or st.session_state.get("scenario") != scenario:
    with st.spinner("Planning robot routes..."):
        st.session_state.update(scenario=scenario, cfg=cfg, strategy=strategy,
                                results={s: simulate(cfg, s) for s in STRATEGIES})
cfg, strategy, results = (st.session_state[k] for k in ("cfg", "strategy", "results"))
current = results[strategy]
other = next(s for s in STRATEGIES if s != strategy)
m, o = current["metrics"], results[other]["metrics"]

for col, key, lower_better in zip(
        st.columns(4),
        ["Orders delivered", "Avg delivery time (s)", "Robot utilization (%)", "Throughput (orders/hour)"],
        [False, True, False, False]):
    col.metric(key, m[key], f"{m[key] - o[key]:+.1f} vs {other}",
               delta_color="off" if "utilization" in key else "inverse" if lower_better else "normal")

tab_live, tab_an, tab_cmp, tab_fleet, tab_data, tab_model = st.tabs(
    ["🎮 Live Warehouse", "📊 Analytics", "🆚 Compare", "🧪 Fleet Experiment", "🗂 Data", "📘 Model"])

with tab_live:
    st.caption(f"Showing: **{strategy}** · toggle 3D, paths, heatmap and effects inside the viewer")
    st.iframe(build_animation(current), height="content")
    st.caption("Mouse wheel: zoom · drag: move · click a robot name: follow camera")

with tab_an:
    timeline = pd.concat([r["timeline"].assign(Strategy=s) for s, r in results.items()])
    a, b = st.columns(2)
    with a:
        show(px.line(timeline, x="time", y="backlog", color="Strategy", color_discrete_map=COLOR,
                     title="Open orders over time", labels={"time": "Time (s)", "backlog": "Orders"}))
    with b:
        show(px.line(timeline, x="time", y="delivered", color="Strategy", color_discrete_map=COLOR,
                     title="Cumulative deliveries", labels={"time": "Time (s)", "delivered": "Orders"}))
    a, b = st.columns(2)
    with a:
        show(px.bar(current["robots"], x="Robot", y="Utilization (%)", color="Orders delivered",
                    color_continuous_scale="Greens", title=f"Robot efficiency ({strategy})"))
    with b:
        orders = pd.concat([r["orders"].assign(Strategy=s) for s, r in results.items()])
        show(px.histogram(orders, x="delivery_time", color="Strategy", barmode="overlay", opacity=.65,
                          nbins=40, color_discrete_map=COLOR, title="Delivery time distribution",
                          labels={"delivery_time": "Seconds"}))
    show(px.imshow(current["heat"], color_continuous_scale=[[0, "#000000"], [0.4, "#14532d"], [0.75, "#22ff88"], [1, "#fefce8"]], title="Traffic heatmap (visits per cell)",
                   aspect="equal"), 460)
    fleet_battery = pd.DataFrame({f"R{i + 1}": b for i, b in enumerate(current["battery"])})
    show(px.line(fleet_battery, title="Battery level over time", labels={"index": "Time (s)", "value": "%"},
                 color_discrete_sequence=px.colors.sequential.Greens[2:]))
    st.subheader("Robot report")
    st.dataframe(current["robots"], hide_index=True)

with tab_cmp:
    st.subheader("Strategy comparison (current settings)")
    st.dataframe(pd.DataFrame({s: r["metrics"] for s, r in results.items()}).astype(float).round(1))
    st.subheader("Scenario comparison")
    if st.button("Compare all scenario presets", type="primary"):
        rows = []
        with st.spinner("Simulating every scenario..."):
            for name, (nr, orate) in SCENARIOS.items():
                for s in STRATEGIES:
                    res = simulate(replace(cfg, robots=nr, order_rate=orate), s)
                    rows.append({"Scenario": name, "Strategy": s, **res["metrics"]})
        st.session_state["cmp"] = pd.DataFrame(rows)
    if "cmp" in st.session_state:
        sdf = st.session_state["cmp"]
        for metric in ["Avg delivery time (s)", "Orders delivered", "Robot utilization (%)"]:
            show(px.bar(sdf, x="Scenario", y=metric, color="Strategy", barmode="group",
                        color_discrete_map=COLOR, title=metric, labels={"Scenario": ""}))
        st.dataframe(sdf, hide_index=True)
        st.download_button("⬇ Download CSV", sdf.to_csv(index=False), "scenarios.csv")

with tab_fleet:
    st.subheader("How does using more robots affect delivery performance?")
    runs = st.slider("Random runs per point", 1, 5, 3)
    if st.button("🧪 Run 1 to 12 robots", type="primary"):
        with st.spinner("Running experiment (can take a little while)..."):
            st.session_state["fleet"] = fleet_experiment(cfg, runs=runs)
    if "fleet" in st.session_state:
        fdf = st.session_state["fleet"]
        for metric in ["Avg delivery time (s)", "Throughput (orders/hour)",
                       "Robot utilization (%)", "Traffic waits (s)"]:
            show(px.line(fdf, x="Robots", y=metric, color="Strategy", markers=True,
                         color_discrete_map=COLOR, title=f"{metric} vs fleet size"), 330)
        st.dataframe(fdf, hide_index=True)
        st.download_button("⬇ Download CSV", fdf.to_csv(index=False), "fleet_experiment.csv")

with tab_data:
    summary = pd.DataFrame({s: r["metrics"] for s, r in results.items()}).astype(float).round(1)
    report = ("<html><meta charset='utf-8'><body style='background:#000;color:#d1fae5;font-family:sans-serif'>"
              "<h1>Smart Warehouse Simulation Report</h1>"
              f"<p>Robots: {cfg.robots} | Orders/min: {cfg.order_rate} | Duration: {cfg.duration}s | "
              f"Stations: {cfg.stations} | Seed: {cfg.seed}</p><h2>Strategy comparison</h2>"
              f"{summary.to_html()}<h2>Robots ({strategy})</h2>{current['robots'].to_html(index=False)}</body></html>")
    st.download_button("📄 Download full report", report, "warehouse_report.html", type="primary")
    st.subheader("Order log")
    st.dataframe(current["orders"], hide_index=True)
    st.download_button("⬇ Orders CSV", current["orders"].to_csv(index=False), "orders.csv")
    st.download_button("⬇ Robots CSV", current["robots"].to_csv(index=False), "robots.csv")

with tab_model:
    st.markdown("""
### System model
| Element | In this simulator |
|---|---|
| Entities | Customer orders |
| Resources | Robots, packing stations, aisle cells |
| Arrivals | Poisson process, random shelf per order |
| Clock | Fixed time step of 1 s; a robot moves one cell per step |
| Trip | Dock → shelf (pick) → packing station (drop) → own dock |
| Battery | 1 unit per cell moved; recharges at the dock when low |
| Express orders | Random share, given priority by both strategies |

### Strategies
- **FIFO:** the oldest order goes to the robot that has been idle longest.
- **Smart (Shortest Job):** picks the robot and order pair with the shortest route; older orders get a bonus.

### Routing
Space-time A* with a reservation table. Each trip is planned around already booked cells,
so two robots never share a cell or swap places.

### Assumptions
Unlimited stock, one item per order, no breakdowns; waiting uses no battery.
A robot takes a new order only after returning to its dock.
Unfinished orders count with the time elapsed so far.
""")
