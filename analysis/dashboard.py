from pathlib import Path
import subprocess

import pandas as pd
import plotly.express as px
import streamlit as st


ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
LIVE_RESULTS = ROOT / "results_demo" / "single"
METRICS = ["makespan", "avg_wait", "max_wait_LOW", "sla_rate_HIGH", "sla_rate", "vm_util"]
PERCENT = {"sla_rate_HIGH", "sla_rate", "vm_util"}
POLICIES = ["ASHTS", "PRIORITY_ESC", "FCFS", "SJF", "GA", "RR",
            "ASHTS_FIXED_ALPHA", "ASHTS_NO_SWITCH"]
POLICY_COLORS = {
    "ASHTS": "#2563eb",
    "PRIORITY_ESC": "#f97316",
    "FCFS": "#16a34a",
    "SJF": "#eab308",
    "GA": "#db2777",
    "RR": "#7c3aed",
    "ASHTS_FIXED_ALPHA": "#0891b2",
    "ASHTS_NO_SWITCH": "#dc2626",
}


def read_csv(path):
    return pd.read_csv(path) if path.exists() else None


def load_summary(folder):
    path = folder / "summary.csv"
    if path.exists():
        return read_csv(path)
    files = sorted(folder.glob("summary_*.csv"))
    frames = [read_csv(f) for f in files]
    return pd.concat([f for f in frames if f is not None], ignore_index=True) if frames else None


def load_live_summary(scenario, load, seed):
    path = LIVE_RESULTS / f"summary_{scenario}_{float(load):.2f}_seed{seed}.csv"
    return read_csv(path)


def choices(data):
    return sorted(data["scenario"].dropna().unique()), sorted(data["load"].dropna().unique())


def filtered(data, scenario, load):
    return data[(data["scenario"] == scenario) &
                (pd.to_numeric(data["load"], errors="coerce") == float(load))]


def table(data, scenario, load, policies=None):
    rows = filtered(data, scenario, load)
    if policies:
        rows = rows[rows["policy"].isin(policies)]
    out = rows.groupby("policy", as_index=True)[METRICS].mean().reindex(
        [p for p in (policies or POLICIES) if p in rows["policy"].unique()])
    display = out.copy()
    for col in PERCENT:
        display[col] *= 100
    return display.style.format({
        "makespan": "{:,.1f}", "avg_wait": "{:,.1f}", "max_wait_LOW": "{:,.1f}",
        "sla_rate_HIGH": "{:.1f}%", "sla_rate": "{:.1f}%", "vm_util": "{:.1f}%"
    }).apply(lambda row: ["background-color: #93c5fd; color: #111827; font-weight: bold"
                           if row.name == "ASHTS" else "" for _ in row], axis=1)


def charts(data, scenario, load, policies=None, title=""):
    rows = filtered(data, scenario, load)
    if policies:
        rows = rows[rows["policy"].isin(policies)]
    agg = rows.groupby("policy", as_index=False)[METRICS].mean()
    for col in PERCENT:
        agg[col] *= 100
    labels = {"max_wait_LOW": "LOW maximum wait", "sla_rate_HIGH": "HIGH SLA violations",
              "avg_wait": "Average wait"}
    colors = {p: POLICY_COLORS.get(p, "#64748b") for p in agg["policy"]}
    for metric in ("max_wait_LOW", "sla_rate_HIGH", "avg_wait"):
        fig = px.bar(agg, x="policy", y=metric, color="policy",
                     color_discrete_map=colors, title=f"{title}{labels[metric]}")
        st.plotly_chart(fig, width="stretch")
    fig = px.scatter(agg, x="max_wait_LOW", y="sla_rate_HIGH", text="policy",
                     color="policy", color_discrete_map=colors,
                     title=f"{title}Fairness vs HIGH-priority SLA")
    st.plotly_chart(fig, width="stretch")


def selectors(data, key):
    scenarios, loads = choices(data)
    scenario = st.selectbox("Scenario", scenarios, key=f"{key}_scenario")
    load = st.selectbox("Load", loads, format_func=lambda x: f"{float(x):.2f}", key=f"{key}_load")
    return scenario, load


def show_results(data, scenario, load, policies=None, title=""):
    if filtered(data, scenario, load).empty:
        st.info("No results are available for this selection.")
        return
    st.subheader(f"{title} Summary")
    st.dataframe(table(data, scenario, load, policies), width="stretch")
    charts(data, scenario, load, policies, title)


st.set_page_config(page_title="AS-HTS Dashboard", layout="wide")
st.title("AS-HTS CloudSim Dashboard")
st.caption("Explore reproducible Java CloudSim scheduling experiments and live runs.")

stored = load_summary(RESULTS)
if stored is None:
    st.warning("No stored results found. Run the experiment first or use the Live run tab.")
    stored = pd.DataFrame(columns=["scenario", "load", "policy"] + METRICS)

results_tab, live_tab, timeline_tab, ablation_tab = st.tabs(
    ["Results explorer", "Live run", "Regime timeline", "Ablation"])

with results_tab:
    if stored.empty:
        st.info("Stored results are unavailable.")
    else:
        scenario, load = selectors(stored, "stored")
        show_results(stored, scenario, load)

with live_tab:
    scenario = st.selectbox("Scenario", ["SHORT_BURSTY", "LONG_BATCH", "MIXED_PRIORITY", "PHASED", "GOCJ"],
                            key="live_scenario")
    load = st.selectbox("Load", [0.70, 0.90, 1.05], format_func=lambda x: f"{x:.2f}", key="live_load")
    seed = st.selectbox("Seed", [1, 2, 3, 4, 5], key="live_seed")
    if st.button("Run simulation"):
        LIVE_RESULTS.mkdir(parents=True, exist_ok=True)
        command = ["scripts\\run.bat", "run", "--scenario", scenario, "--load", str(load),
                   "--seed", str(seed), "--out", str(LIVE_RESULTS)]
        with st.spinner("Running Java CloudSim simulation..."):
            result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, shell=True)
        if result.returncode:
            st.error("The simulation failed.")
            st.code(result.stderr or result.stdout)
        else:
            live_summary = load_live_summary(scenario, load, seed)
            if live_summary is None:
                st.error("The run completed, but its summary CSV was not found.")
            else:
                live_summary["scenario"] = scenario
                st.session_state["live_summary"] = live_summary
                st.session_state["live_selection"] = (scenario, float(load), int(seed))
                st.success("Simulation completed.")
            if result.stdout:
                st.code(result.stdout)
    live = st.session_state.get("live_summary")
    selection = st.session_state.get("live_selection")
    if live is not None and selection == (scenario, float(load), int(seed)):
        show_results(live, scenario, load, title="Live run")
        rows = filtered(live, scenario, load).groupby("policy")[METRICS].mean()
        if {"ASHTS", "PRIORITY_ESC"}.issubset(rows.index):
            base, proposed = rows.loc["PRIORITY_ESC"], rows.loc["ASHTS"]

            def relative_change(value, reference):
                return "n/a" if reference == 0 else f"{(value / reference - 1) * 100:.1f}%"

            st.subheader("AS-HTS vs PRIORITY_ESC")
            st.write({
                "max_wait_LOW change": relative_change(
                    float(proposed["max_wait_LOW"]), float(base["max_wait_LOW"])),
                "SLA-HIGH change": f"{(float(proposed['sla_rate_HIGH']) - float(base['sla_rate_HIGH'])) * 100:.1f} percentage points",
                "avg_wait change": relative_change(
                    float(proposed["avg_wait"]), float(base["avg_wait"])),
            })

with timeline_tab:
    live = st.session_state.get("live_summary")
    source = stored if not stored.empty else live
    if source.empty:
        st.info("Timeline choices are unavailable.")
    else:
        scenario, load = selectors(source, "timeline")
        seeds = sorted(source[source.scenario == scenario].seed.unique())
        seed = st.selectbox("Seed", seeds, key="timeline_seed")
        live_path = LIVE_RESULTS / f"{scenario}_{float(load):.2f}_seed{seed}_ASHTS_timeline.csv"
        path = live_path if live_path.exists() else (
            RESULTS / "timeline" / f"{scenario}_{float(load):.2f}_ASHTS.csv")
        if path.exists():
            timeline = pd.read_csv(path)
            regime_fig = px.scatter(timeline, x="time", y="stable_regime", color="stable_regime",
                                    title="AS-HTS stable regime over time")
            st.plotly_chart(regime_fig, width="stretch")
            mean_fig = px.line(timeline, x="time", y="window_mean_mi",
                               title="Rolling mean task length")
            st.plotly_chart(mean_fig, width="stretch")
            st.dataframe(timeline, width="stretch")
        else:
            st.info(f"No timeline file found: {path.name}")

with ablation_tab:
    if stored.empty:
        st.info("Stored results are unavailable.")
    else:
        scenario, load = selectors(stored, "ablation")
        policies = ["ASHTS", "ASHTS_FIXED_ALPHA", "ASHTS_NO_SWITCH", "PRIORITY_ESC"]
        show_results(stored, scenario, load, policies, "Ablation")
