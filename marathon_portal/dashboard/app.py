"""
dashboard/app.py
-----------------
Streamlit dashboard for the Marathon Registration Portal.
Reads cleaned CSVs from data/processed/.

Run:  streamlit run dashboard/app.py
"""

from pathlib import Path
import sys

import pandas as pd
import streamlit as st
import plotly.express as px
import plotly.graph_objects as go

# ─────────────────────────────────────────────────────────────
# Page config
# ─────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="🏃 Marathon Registration Portal",
    page_icon="🏅",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ─────────────────────────────────────────────────────────────
# Custom CSS
# ─────────────────────────────────────────────────────────────
st.markdown("""
<style>
    .main { background-color: #0f1117; }
    .metric-card {
        background: linear-gradient(135deg, #1a1f2e, #252b3b);
        border-radius: 12px;
        padding: 20px;
        border-left: 4px solid #f97316;
        box-shadow: 0 4px 6px rgba(0,0,0,0.3);
    }
    .metric-label { color: #9ca3af; font-size: 0.85rem; font-weight: 600; text-transform: uppercase; }
    .metric-value { color: #f97316; font-size: 2rem; font-weight: 800; }
    h1 { color: #f97316 !important; }
    h2, h3 { color: #e5e7eb !important; }
    .stSelectbox label { color: #9ca3af; }
</style>
""", unsafe_allow_html=True)

# ─────────────────────────────────────────────────────────────
# Data loading
# ─────────────────────────────────────────────────────────────
PROJ_ROOT = Path(__file__).resolve().parents[1]
PROC_DIR  = PROJ_ROOT / "data" / "processed"

@st.cache_data(ttl=300)
def load_data():
    def read(name):
        path = PROC_DIR / f"{name}_clean.csv"
        if path.exists():
            return pd.read_csv(path)
        # fallback to raw
        path2 = PROJ_ROOT / "data" / "raw" / f"{name}.csv"
        return pd.read_csv(path2) if path2.exists() else pd.DataFrame()

    participants  = read("participants")
    registrations = read("registrations")
    events        = read("events")
    results       = read("results")

    # Merge for analysis
    merged = (
        registrations
        .merge(participants,  on="participant_id", how="left")
        .merge(events[["event_id","name","city","distance_km","date"]], on="event_id", how="left", suffixes=("","_event"))
    )
    if not results.empty:
        merged = merged.merge(
            results[["registration_id","finish_time","finish_time_secs","status","pace_per_km","position_overall"]],
            on="registration_id", how="left",
        )
    return participants, registrations, events, results, merged


participants, registrations, events, results, merged = load_data()

# ─────────────────────────────────────────────────────────────
# Sidebar filters
# ─────────────────────────────────────────────────────────────
st.sidebar.image("https://img.icons8.com/fluency/96/marathon.png", width=80)
st.sidebar.title("🏃 Marathon Portal")
st.sidebar.markdown("---")

event_options = ["All Events"] + sorted(events["name"].dropna().tolist()) if not events.empty else ["All Events"]
selected_event = st.sidebar.selectbox("🏆 Filter by Event", event_options)

if "gender" in participants.columns:
    gender_options = ["All"] + sorted(participants["gender"].dropna().unique().tolist())
    selected_gender = st.sidebar.selectbox("⚧ Filter by Gender", gender_options)
else:
    selected_gender = "All"

st.sidebar.markdown("---")
st.sidebar.info("Dashboard auto-refreshes every 5 min. Data from `data/processed/`.")

# Apply filters
df = merged.copy()
if selected_event != "All Events" and "name" in df.columns:
    df = df[df["name"] == selected_event]
if selected_gender != "All" and "gender" in df.columns:
    df = df[df["gender"] == selected_gender]

# ─────────────────────────────────────────────────────────────
# Header
# ─────────────────────────────────────────────────────────────
st.title("🏅 Marathon Registration Portal")
st.markdown("**Real-time analytics dashboard for race registrations, demographics, and performance**")
st.markdown("---")

# ─────────────────────────────────────────────────────────────
# KPI Cards
# ─────────────────────────────────────────────────────────────
col1, col2, col3, col4, col5 = st.columns(5)

total_reg  = len(df)
total_part = df["participant_id"].nunique() if "participant_id" in df.columns else 0
paid       = len(df[df["payment_status"] == "Paid"]) if "payment_status" in df.columns else 0
finishers  = len(df[df["status"] == "Finished"]) if "status" in df.columns else 0
revenue    = df["amount_paid"].sum() if "amount_paid" in df.columns else 0

col1.metric("🎟️ Total Registrations", f"{total_reg:,}")
col2.metric("👟 Unique Participants",  f"{total_part:,}")
col3.metric("💳 Paid Registrations",  f"{paid:,}")
col4.metric("🏁 Finishers",           f"{finishers:,}")
col5.metric("💰 Revenue (₹)",         f"₹{revenue:,.0f}")

st.markdown("---")

# ─────────────────────────────────────────────────────────────
# Row 1: Registrations per Event | City-wise participation
# ─────────────────────────────────────────────────────────────
r1c1, r1c2 = st.columns(2)

with r1c1:
    st.subheader("📊 Registrations per Event")
    if "name" in df.columns:
        event_counts = df.groupby("name").size().reset_index(name="registrations").sort_values("registrations", ascending=True)
        fig = px.bar(
            event_counts, x="registrations", y="name", orientation="h",
            color="registrations", color_continuous_scale="Oranges",
            title="",
        )
        fig.update_layout(
            plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
            font_color="#e5e7eb", yaxis_title="", xaxis_title="Registrations",
            coloraxis_showscale=False, height=350,
        )
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.warning("Event data unavailable.")

with r1c2:
    st.subheader("🌆 City-wise Participation")
    if "city" in df.columns:
        city_counts = df["city"].dropna().value_counts().head(15).reset_index()
        city_counts.columns = ["city","count"]
        fig = px.bar(
            city_counts, x="city", y="count",
            color="count", color_continuous_scale="Sunsetdark",
        )
        fig.update_layout(
            plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
            font_color="#e5e7eb", xaxis_tickangle=-30,
            coloraxis_showscale=False, height=350,
        )
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.warning("City data unavailable.")

# ─────────────────────────────────────────────────────────────
# Row 2: Age Distribution | Gender Ratio
# ─────────────────────────────────────────────────────────────
r2c1, r2c2 = st.columns(2)

with r2c1:
    st.subheader("📈 Age Distribution")
    if "age" in df.columns:
        age_series = pd.to_numeric(df["age"], errors="coerce").dropna()
        fig = px.histogram(
            x=age_series, nbins=30,
            color_discrete_sequence=["#f97316"],
            labels={"x": "Age"},
        )
        fig.update_layout(
            plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
            font_color="#e5e7eb", height=350,
            bargap=0.05,
        )
        fig.add_vline(x=age_series.mean(), line_dash="dash", line_color="#60a5fa",
                      annotation_text=f"Mean: {age_series.mean():.1f}", annotation_font_color="#60a5fa")
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.warning("Age data unavailable.")

with r2c2:
    st.subheader("⚧ Gender Ratio")
    if "gender" in df.columns:
        gender_counts = df["gender"].dropna().value_counts().reset_index()
        gender_counts.columns = ["gender","count"]
        fig = px.pie(
            gender_counts, values="count", names="gender",
            color_discrete_sequence=["#f97316","#60a5fa","#a78bfa"],
            hole=0.45,
        )
        fig.update_layout(
            paper_bgcolor="rgba(0,0,0,0)", font_color="#e5e7eb", height=350
        )
        fig.update_traces(textinfo="percent+label")
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.warning("Gender data unavailable.")

# ─────────────────────────────────────────────────────────────
# Row 3: Top Runners | Registration Trend
# ─────────────────────────────────────────────────────────────
r3c1, r3c2 = st.columns(2)

with r3c1:
    st.subheader("🥇 Top 15 Fastest Runners")
    if "finish_time_secs" in df.columns and "status" in df.columns:
        top_runners = (
            df[df["status"] == "Finished"]
            .dropna(subset=["finish_time_secs"])
            .nsmallest(15, "finish_time_secs")
            [["first_name","last_name","city","gender","finish_time","pace_per_km","name"]]
            .copy()
        )
        if not top_runners.empty:
            top_runners["Runner"] = (
                top_runners["first_name"].fillna("") + " " + top_runners["last_name"].fillna("")
            ).str.strip()
            st.dataframe(
                top_runners[["Runner","city","gender","finish_time","pace_per_km","name"]]
                .rename(columns={"city":"City","gender":"Gender",
                                 "finish_time":"Time","pace_per_km":"Pace/km","name":"Event"}),
                use_container_width=True,
                height=400,
            )
        else:
            st.info("No finishers found for selected filters.")
    else:
        st.warning("Results data unavailable.")

with r3c2:
    st.subheader("📅 Cumulative Registration Trend")
    if "registration_date" in df.columns:
        df["reg_date"] = pd.to_datetime(df["registration_date"], errors="coerce")
        daily = (
            df.dropna(subset=["reg_date"])
            .groupby(df["reg_date"].dt.date)
            .size()
            .reset_index(name="count")
        )
        daily.columns = ["date","count"]
        daily = daily.sort_values("date")
        daily["cumulative"] = daily["count"].cumsum()
        fig = go.Figure()
        fig.add_trace(go.Scatter(
            x=daily["date"], y=daily["cumulative"],
            mode="lines", name="Cumulative",
            line=dict(color="#f97316", width=2),
            fill="tozeroy", fillcolor="rgba(249,115,22,0.1)",
        ))
        fig.update_layout(
            plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
            font_color="#e5e7eb", height=400,
            xaxis_title="Date", yaxis_title="Cumulative Registrations",
        )
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.warning("Registration date data unavailable.")

# ─────────────────────────────────────────────────────────────
# Row 4: Payment Status | Category Breakdown
# ─────────────────────────────────────────────────────────────
r4c1, r4c2 = st.columns(2)

with r4c1:
    st.subheader("💳 Payment Status Breakdown")
    if "payment_status" in df.columns:
        pay = df["payment_status"].value_counts().reset_index()
        pay.columns = ["status","count"]
        fig = px.bar(
            pay, x="status", y="count",
            color="status",
            color_discrete_map={"Paid":"#22c55e","Pending":"#f59e0b","Refunded":"#ef4444","Unknown":"#6b7280"},
        )
        fig.update_layout(
            plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
            font_color="#e5e7eb", showlegend=False, height=300,
        )
        st.plotly_chart(fig, use_container_width=True)

with r4c2:
    st.subheader("🏷️ Category Distribution")
    if "category" in df.columns:
        cat = df["category"].dropna().value_counts().reset_index()
        cat.columns = ["category","count"]
        fig = px.pie(cat, values="count", names="category",
                     color_discrete_sequence=px.colors.qualitative.Set3, hole=0.3)
        fig.update_layout(paper_bgcolor="rgba(0,0,0,0)", font_color="#e5e7eb", height=300)
        st.plotly_chart(fig, use_container_width=True)

# ─────────────────────────────────────────────────────────────
# Raw data explorer
# ─────────────────────────────────────────────────────────────
st.markdown("---")
with st.expander("🔍 Raw Data Explorer", expanded=False):
    table_choice = st.selectbox("Choose table", ["Merged View", "Participants", "Registrations", "Events", "Results"])
    table_map = {
        "Merged View":    df,
        "Participants":   participants,
        "Registrations":  registrations,
        "Events":         events,
        "Results":        results,
    }
    st.dataframe(table_map[table_choice], use_container_width=True, height=400)
    st.caption(f"{len(table_map[table_choice]):,} rows | {table_map[table_choice].shape[1]} columns")

st.markdown("---")
st.caption("🏃 Marathon Registration Portal v1.0  |  Built with Streamlit + Plotly  |  Data Engineering Capstone")
