from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # repo root, for db.session below

load_dotenv()

from db.session import engine  # reuse the scraper's existing engine/config, no duplicate connection logic

FAVICON_PATH = Path(__file__).resolve().parent.parent / "assets" / "job_dragon.png"

st.set_page_config(
    page_title="Job Postings",
    page_icon=str(FAVICON_PATH),
    layout="wide")


@st.cache_data(ttl=300)
def load_postings() -> pd.DataFrame:
    df = pd.read_sql(
        "SELECT feed, company, external_id, title, location, url, department, posted_at, first_seen_at, "
        "seniority, country, city, category, tier, role_family, remote, requires_clearance, notify_status, is_active "
        "FROM job_postings",
        engine,
        parse_dates=["posted_at", "first_seen_at"],
    )
    df["effective_date"] = df["posted_at"].fillna(df["first_seen_at"])
    return df


@st.cache_data(ttl=300)
def load_health() -> pd.DataFrame:
    return pd.read_sql(
        "SELECT company, feed, ats, last_run_at, last_success_at, consecutive_failures, last_error, "
        "seeded_at, last_job_count, last_incomplete FROM scraper_health",
        engine,
        parse_dates=["last_run_at", "last_success_at", "seeded_at"],
    )


@st.cache_data(ttl=300)
def load_watchers() -> pd.DataFrame:
    """europe_tech page watchers (scrapers.watch): one row per watched URL."""
    return pd.read_sql(
        "SELECT company, url, checked_at, changed_at, pending_lines IS NOT NULL AS queued FROM page_watch "
        "ORDER BY changed_at DESC, company",
        engine,
        parse_dates=["checked_at", "changed_at"],
    )


@st.cache_data(ttl=300)
def load_host_stats() -> pd.DataFrame:
    """Per feed and HTTP host over the last 7 days (run_host_stats, filled by scrapers.http via the scheduler)."""
    return pd.read_sql(
        "SELECT feed, host, count(*) AS runs, sum(requests) AS requests, sum(http_429) AS http_429, "
        "sum(http_5xx) AS http_5xx, sum(retry_after_s) AS retry_after_s, sum(cooled_down) AS cool_downs, "
        "max(started_at) AS last_run FROM run_host_stats WHERE started_at >= datetime('now', '-7 days') "
        "GROUP BY feed, host ORDER BY sum(http_429) DESC, sum(requests) DESC",
        engine,
        parse_dates=["last_run"],
    )


all_df = load_postings()

st.title("Job Postings Dashboard")

if all_df.empty:
    st.info("No postings in the database yet.")
    st.stop()

feeds = sorted(all_df["feed"].dropna().unique().tolist(), key=lambda f: (f != "munich", f))
feed = st.segmented_control("Feed", feeds, default=feeds[0], key="feed") or feeds[0]
df = all_df[all_df["feed"] == feed]
europe = feed != "munich"  # classified feeds carry seniority/country/category/tier

companies = sorted(df["company"].dropna().unique().tolist())
min_date = df["effective_date"].min().date()
max_date = df["effective_date"].max().date()
# ponytail: widened from 30 -> 90 days. Root cause of the Apple under-count
# bug was postings with an accurate-but-old posted_at falling outside the
# window; a wider default makes that less likely to bite silently. The
# "Show all dates" checkbox below covers the rest.
default_start = max(min_date, date.today() - timedelta(days=90))

filter_col1, filter_col2, filter_col3 = st.columns([2, 2, 2])
with filter_col1:
    # empty selection = no company filter applied, so the dropdown doesn't
    # default to a wall of pills for every company
    selected_companies = st.multiselect("Company", companies, placeholder="All companies")
with filter_col2:
    # disabled= needs the checkbox value before it's drawn, so read last
    # run's state here; the checkbox widget itself renders below the date
    # picker and keeps that state in sync via its key.
    date_range = st.date_input(
        "Date range",
        value=(default_start, max_date),
        min_value=min_date,
        max_value=max_date,
        disabled=st.session_state.get("show_all_dates", False),
    )
    show_all_dates = st.checkbox("Show all dates (ignore date filter)", key="show_all_dates")
    show_today_only = st.checkbox("Jobs added today", key="show_today_only")
with filter_col3:
    keyword = st.text_input("Keyword search (title / department)")

if europe:
    def opts(col):
        return sorted(df[col].dropna().unique().tolist())

    countries = sorted({c for v in df["country"].dropna() for c in v.split(",") if c})
    ecol1, ecol5, ecol2, ecol3, ecol4 = st.columns(5)
    sel_seniority = ecol1.multiselect("Seniority", opts("seniority"), placeholder="All")
    sel_family = ecol5.multiselect("Role family", opts("role_family"), placeholder="All")
    sel_country = ecol2.multiselect("Country", countries, placeholder="All")
    sel_category = ecol3.multiselect("Category", opts("category"), placeholder="All")
    sel_tier = ecol4.multiselect("Tier", [int(t) for t in opts("tier")], placeholder="All")

filtered = df if not selected_companies else df[df["company"].isin(selected_companies)]

if europe:
    if sel_seniority:
        filtered = filtered[filtered["seniority"].isin(sel_seniority)]
    if sel_family:
        filtered = filtered[filtered["role_family"].isin(sel_family)]
    if sel_country:
        # country is comma-joined ISO-2 for multi-location postings
        filtered = filtered[filtered["country"].fillna("").str.split(",").apply(lambda cs: bool(set(cs) & set(sel_country)))]
    if sel_category:
        filtered = filtered[filtered["category"].isin(sel_category)]
    if sel_tier:
        filtered = filtered[filtered["tier"].isin(sel_tier)]

if not show_all_dates and isinstance(date_range, tuple) and len(date_range) == 2:
    start, end = date_range
    filtered = filtered[(filtered["effective_date"].dt.date >= start) & (filtered["effective_date"].dt.date <= end)]

if show_today_only:
    today = date.today()
    filtered = filtered[filtered["first_seen_at"].dt.date == today]

if keyword:
    kw = keyword.lower()
    filtered = filtered[
        filtered["title"].str.lower().str.contains(kw, na=False)
        | filtered["department"].str.lower().str.contains(kw, na=False)
    ]

filtered = filtered.sort_values("first_seen_at", ascending=False).reset_index(drop=True)

col1, col2 = st.columns(2)
col1.metric("Postings shown", len(filtered))
col2.metric("Distinct companies", filtered["company"].nunique())

display_cols = ["company", "title", "location", "department", "posted_at", "first_seen_at"]
if europe:
    display_cols = ["company", "title", "seniority", "role_family", "country", "city", "category", "tier", "notify_status", "first_seen_at"]
event = st.dataframe(
    filtered[display_cols],
    width="stretch",
    hide_index=True,
    on_select="rerun",
    selection_mode="single-row",
)

selected_rows = event.selection.rows if event and event.selection else []
if selected_rows:
    row = filtered.iloc[selected_rows[0]]

    def fmt(val):
        return "—" if pd.isna(val) else val

    st.subheader(row["title"])
    st.write(f"**Company:** {row['company']}")
    st.write(f"**Location:** {fmt(row['location'])}")
    st.write(f"**Department:** {fmt(row['department'])}")
    if europe:
        st.write(f"**Seniority:** {fmt(row['seniority'])} · **Role family:** {fmt(row['role_family'])} · "
                 f"**Category/tier:** {fmt(row['category'])} / {fmt(row['tier'])}")
        st.write(f"**Remote:** {fmt(row['remote'])} · **Clearance:** {fmt(row['requires_clearance'])} · "
                 f"**Notify status:** {row['notify_status']}")
    st.write(f"**Posted at:** {fmt(row['posted_at'])}")
    st.write(f"**First seen:** {fmt(row['first_seen_at'])}")
    if pd.notna(row["url"]):
        st.link_button("Open original posting ↗", row["url"])
else:
    st.caption("Click a row above to see full details.")

st.subheader("Scraper health")
health = load_health()
health = health[health["feed"].fillna("munich") == feed]
failing = int((health["consecutive_failures"].fillna(0) > 0).sum())
hcol1, hcol2, hcol3, hcol4 = st.columns(4)
hcol1.metric("Scrapers", len(health))
hcol2.metric("Failing", failing)
hcol3.metric("Incomplete last run", int(health["last_incomplete"].notna().sum()))
hcol4.metric("Not seeded yet", int(health["seeded_at"].isna().sum()))
st.dataframe(
    health.drop(columns="feed").sort_values(["consecutive_failures", "company"], ascending=[False, True]),
    width="stretch",
    hide_index=True,
)

if feed == "europe_tech":
    watchers = load_watchers()
    if not watchers.empty:
        st.caption("Page watchers (health rows above: ats = watch); changed_at = last change, queued = undelivered")
        st.dataframe(watchers, width="stretch", hide_index=True, key="watchers")

hosts = load_host_stats()
hosts = hosts[hosts["feed"] == feed]
if not hosts.empty:
    st.caption("HTTP load per host, last 7 days (attempts incl. retries; a cool-down skipped the host for one run)")
    st.dataframe(hosts.drop(columns="feed"), width="stretch", hide_index=True)
