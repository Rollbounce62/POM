import json
import math
import os
from datetime import datetime
import pandas as pd
import requests
import streamlit as st
from nba_api.stats.endpoints import leaguedashteamstats, playergamelog
from nba_api.stats.static import players, teams

st.set_page_config(
    page_title="All-Sports & Kalshi Research Desk",
    page_icon="🏆",
    layout="wide",
    initial_sidebar_state="collapsed",
)

DATA_DIR = "desk_data"
TRADES_FILE = os.path.join(DATA_DIR, "trades_log.csv")
NOTES_FILE = os.path.join(DATA_DIR, "player_splits.json")
CONFIG_FILE = os.path.join(DATA_DIR, "bankroll_config.json")
os.makedirs(DATA_DIR, exist_ok=True)

SPORT_ENDPOINTS = {
    "NBA": ("basketball", "nba"),
    "NFL": ("football", "nfl"),
    "MLB": ("baseball", "mlb"),
    "NHL": ("hockey", "nhl"),
    "NCAAF": ("football", "college-football"),
    "NCAAB": ("basketball", "mens-college-basketball"),
}

OUTDOOR_STADIUMS = {
    "BUF": ("Highmark Stadium", 42.7738, -78.7870),
    "MIA": ("Hard Rock Stadium", 25.9580, -80.2389),
    "NE": ("Gillette Stadium", 42.0909, -71.2643),
    "NYJ": ("MetLife Stadium", 40.8128, -74.0742),
    "NYG": ("MetLife Stadium", 40.8128, -74.0742),
    "BAL": ("M&T Bank Stadium", 39.2780, -76.6227),
    "CIN": ("Paycor Stadium", 39.0955, -84.5161),
    "CLE": ("Huntington Bank Field", 41.5061, -81.6995),
    "PIT": ("Acrisure Stadium", 40.4468, -80.0158),
    "JAX": ("EverBank Stadium", 30.3239, -81.6373),
    "TEN": ("Nissan Stadium", 36.1665, -86.7713),
    "DEN": ("Empower Field at Mile High", 39.7439, -105.0201),
    "KC": ("GEHA Field at Arrowhead", 39.0489, -94.4839),
    "PHI": ("Lincoln Financial Field", 39.9008, -75.1675),
    "WAS": ("Northwest Stadium", 38.9076, -76.8645),
    "CHI": ("Soldier Field", 41.8623, -87.6167),
    "GB": ("Lambeau Field", 44.5013, -88.0622),
    "CAR": ("Bank of America Stadium", 35.2258, -80.8528),
    "TB": ("Raymond James Stadium", 27.9759, -82.5033),
    "SF": ("Levi's Stadium", 37.4033, -121.9694),
    "SEA": ("Lumen Field", 47.5952, -122.3316),
    "BOS": ("Fenway Park", 42.3467, -71.0972),
    "NYY": ("Yankee Stadium", 40.8296, -73.9262),
    "NYM": ("Citi Field", 40.7571, -73.8458),
    "CHC": ("Wrigley Field", 41.9484, -87.6553),
    "CWS": ("Rate Field", 41.8299, -87.6338),
    "LAD": ("Dodger Stadium", 34.0739, -118.2400),
    "SD": ("Petco Park", 32.7076, -117.1570),
    "COL": ("Coors Field", 39.7559, -104.9942),
    "ATL": ("Truist Park", 33.8908, -84.4678),
    "STL": ("Busch Stadium", 38.6226, -90.1928),
    "MIN": ("Target Field", 44.9817, -93.2776),
    "DET": ("Comerica Park", 42.3390, -83.0485),
    "OAK": ("Sutter Health Park", 38.5804, -121.5138),
    "LAA": ("Angel Stadium", 33.8003, -117.8827),
}


def load_config():
    default = {
        "total_bankroll": 100.0,
        "sports_pct": 70,
        "short_pct": 30,
        "risk_profile": "Balanced (Medium Risk)",
    }
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, "r") as f:
            return {**default, **json.load(f)}
    return default


def save_config(cfg):
    with open(CONFIG_FILE, "w") as f:
        json.dump(cfg, f, indent=2)


def load_trades():
    cols = [
        "Date",
        "Sport / Bucket",
        "Risk Tier",
        "Market / Player",
        "Entry (¢)",
        "Contracts",
        "Stake ($)",
        "Fees ($)",
        "Status",
        "Net P&L ($)",
        "Why / Notes",
    ]
    if os.path.exists(TRADES_FILE):
        df = pd.read_csv(TRADES_FILE)
        for c in cols:
            if c not in df.columns:
                df[c] = ""
        return df[cols]
    return pd.DataFrame(columns=cols)


def save_trades(df):
    df.to_csv(TRADES_FILE, index=False)


def load_notes():
    if os.path.exists(NOTES_FILE):
        with open(NOTES_FILE, "r") as f:
            return json.load(f)
    starter_notes = [
        {
            "sport": "NBA",
            "player": "Zion Williamson (NOP)",
            "prop_type": "Assists",
            "season_avg": "2.9 APG (1.5 1H / 1.3 2H)",
            "best_window": "Q1 (0.9) & Q4 (0.7)",
            "tendency": "Score-first nights (25+ pts) often cap assists at 2-3. Home avg (2.5 APG) is lower than road.",
            "updated": "2026-12-08",
        },
        {
            "sport": "NBA",
            "player": "Jalen Johnson (ATL)",
            "prop_type": "Points",
            "season_avg": "20.8 PPG (10.9 1H / 9.9 2H)",
            "best_window": "1st Quarter (6.2 PPG)",
            "tendency": "Sets tone early; ~52% of scoring happens before halftime.",
            "updated": "2026-12-08",
        },
        {
            "sport": "NFL",
            "player": "Outdoor Wind Rule (15+ mph)",
            "prop_type": "Passing / Kicking Unders",
            "season_avg": "Wind >= 15 mph",
            "best_window": "Open-air cold/windy stadiums",
            "tendency": "Sustained winds over 15 mph depress deep passing efficiency and boost RB checkdowns/rushing volume.",
            "updated": "2026-12-10",
        },
    ]
    save_notes(starter_notes)
    return starter_notes


def save_notes(notes):
    with open(NOTES_FILE, "w") as f:
        json.dump(notes, f, indent=2)


def kalshi_fee(contracts: int, price_cents: int, is_maker: bool = False) -> float:
    if is_maker or contracts <= 0 or price_cents <= 0 or price_cents >= 100:
        return 0.0
    p = price_cents / 100.0
    raw_fee = 0.07 * contracts * p * (1.0 - p)
    return math.ceil(raw_fee * 100) / 100.0


@st.cache_data(ttl=900)
def fetch_stadium_weather(lat: float, lon: float):
    url = "https://open-meteo.com"
    params = {
        "latitude": lat,
        "longitude": lon,
        "current": "temperature_2m,precipitation,wind_speed_10m,wind_gusts_10m",
        "temperature_unit": "fahrenheit",
        "wind_speed_unit": "mph",
        "precipitation_unit": "inch",
    }
    try:
        r = requests.get(url, params=params, timeout=8)
        r.raise_for_status()
        cur = r.json().get("current", {})
        temp = cur.get("temperature_2m", "N/A")
        wind = cur.get("wind_speed_10m", 0)
        gusts = cur.get("wind_gusts_10m", 0)
        precip = cur.get("precipitation", 0)

        flag = "🟢 Calm"
        if wind >= 15 or gusts >= 22:
            flag = "🔴 HIGH WIND"
        elif precip > 0.01:
            flag = "🟡 RAIN / SNOW"
        elif temp != "N/A" and temp <= 32:
            flag = "🔵 FREEZING"

        return f"{flag} | {temp}°F, Wind {wind} mph (Gusts {gusts}), Precip {precip}\""
    except Exception:
        return "Weather unavailable"


@st.cache_data(ttl=180)
def fetch_sport_slate(sport_key: str):
    cat, league = SPORT_ENDPOINTS[sport_key]
    url = f"https://espn.com{cat}/{league}/scoreboard"
    try:
        r = requests.get(url, timeout=10)
        r.raise_for_status()
        events = r.json().get("events", [])
        games = []
        for ev in events:
            comp = ev.get("competitions", [{}])[0]
            competitors = comp.get("competitors", [])
            if len(competitors) < 2:
                continue
            home = next((c for c in competitors if c.get("homeAway") == "home"), competitors[0])
            away = next((c for c in competitors if c.get("homeAway") == "away"), competitors[1])
            home_abbr = home["team"].get("abbreviation", "")
            away_abbr = away["team"].get("abbreviation", "")

            odds_list = comp.get("odds", [])
            spread = odds_list[0].get("details", "N/A") if odds_list else "N/A"
            ou = odds_list[0].get("overUnder", "N/A") if odds_list else "N/A"

            venue = comp.get("venue", {})
            is_indoor = venue.get("indoor", False)

            if sport_key in ("NBA", "NHL", "NCAAB") or is_indoor:
                weather_str = "🏟️ Indoor / Controlled"
            elif sport_key in ("NFL", "MLB") and home_abbr in OUTDOOR_STADIUMS:
                stad_name, lat, lon = OUTDOOR_STADIUMS[home_abbr]
                weather_str = f"{stad_name}: {fetch_stadium_weather(lat, lon)}"
            else:
                city = venue.get("address", {}).get("city", "Outdoor Venue")
                weather_str = f"🌤️ Outdoor ({city}) — Check Custom Weather Below"

            games.append(
                {
                    "Matchup": f"{away_abbr} @ {home_abbr}",
                    "Status": ev.get("status", {}).get("type", {}).get("shortDetail", ""),
                    "Score": f"{away.get('score', '0')} - {home.get('score', '0')}",
                    "Spread": spread,
                    "Total (O/U)": ou,
                    "Stadium Weather": weather_str,
                }
            )
        return pd.DataFrame(games)
    except Exception as e:
        return pd.DataFrame({"Error": [f"Could not fetch {sport_key} slate: {e}"]})


@st.cache_data(ttl=600)
def fetch_sport_injuries(sport_key: str):
    if sport_key in ("NCAAF", "NCAAB"):
        return pd.DataFrame({"Info": ["Check college beat reporters before kickoff/tip-off."]})
    cat, league = SPORT_ENDPOINTS[sport_key]
    url = f"https://espn.com{cat}/{league}/injuries"
    try:
        r = requests.get(url, timeout=10)
        r.raise_for_status()
        data = r.json().get("injuries", [])
        rows = []
        for team_block in data:
            team_name = team_block.get("displayName", "Unknown")
            for item in team_block.get("injuries", []):
                athlete = item.get("athlete", {})
                rows.append(
                    {
                        "Team": team_name,
                        "Player": athlete.get("displayName", ""),
                        "Pos": athlete.get("position", {}).get("abbreviation", ""),
                        "Status": item.get("status", ""),
                        "Details": item.get("shortComment", ""),
                    }
                )
        return pd.DataFrame(rows)
    except Exception as e:
return pd.DataFrame({"Error": [f"Could not fetch {sport_key} injuries: {e}"]})
@st.cache_data(ttl=120)
def fetch_kalshi_markets(search_term: str = ""):
url = "kalshi.com"
params = {"status": "open", "limit": 100}
try:
r = requests.get(url, params=params, timeout=10)
r.raise_for_status()
markets = r.json().get("markets", [])
rows = []
for m in markets:
title = m.get("title", "")
ticker = m.get("ticker", "")
if search_term and search_term.lower() not in f"{title} {ticker}".lower():
continue
yes_ask = m.get("yes_ask", 0)
yes_bid = m.get("yes_bid", 0)
vol = m.get("volume", 0)
rows.append(
{
"Ticker": ticker,
"Market": title,
"Yes Bid (¢)": yes_bid,
"Yes Ask (¢)": yes_ask,
"Spread (¢)": max(0, yes_ask - yes_bid),
"Volume": vol,
}
)
return pd.DataFrame(rows)
except Exception as e:
return pd.DataFrame({"Error": [f"Could not reach Kalshi API: {e}"]})
@st.cache_data(ttl=1800)
def fetch_nba_defense_stats(season="2026-27"):
try:
adv = leaguedashteamstats.LeagueDashTeamStats(
season=season, measure_type_detailed_defense="Advanced"
).get_data_frames()[0]
opp = leaguedashteamstats.LeagueDashTeamStats(
season=season, measure_type_detailed_defense="Opponent", per_mode_detailed="PerGame"
).get_data_frames()[0]
merged = pd.merge(
adv[["TEAM_ID", "TEAM_NAME", "DEF_RATING", "PACE"]],
opp[["TEAM_ID", "OPP_PTS", "OPP_REB", "OPP_AST", "OPP_FG3M"]],
on="TEAM_ID",
)
merged["Def Rank"] = merged["DEF_RATING"].rank(ascending=True).astype(int)
merged["Pace Rank"] = merged["PACE"].rank(ascending=False).astype(int)
merged = merged.rename(
columns={
"TEAM_NAME": "Team",
"DEF_RATING": "Def Rating",
"PACE": "Pace",
"OPP_PTS": "Opp PTS",
"OPP_REB": "Opp REB",
"OPP_AST": "Opp AST",
"OPP_FG3M": "Opp 3PM",
}
)
return merged.sort_values("Def Rank")
except Exception as e:
return pd.DataFrame({"Error": [f"Could not load NBA defense stats: {e}"]})
@st.cache_data(ttl=900)
def fetch_nba_player_logs(player_id: int, season="2026-27"):
try:
df = playergamelog.PlayerGameLog(player_id=player_id, season=season).get_data_frames()[0]
if df.empty:
return df
df["PRA"] = df["PTS"] + df["REB"] + df["AST"]
df["OPP"] = df["MATCHUP"].apply(lambda x: x.split(" ")[-1])
df["LOC"] = df["MATCHUP"].apply(lambda x: "Away" if "@" in x else "Home")
df["MIN_NUM"] = pd.to_numeric(df["MIN"], errors="coerce").fillna(0)
return df
except Exception:
return pd.DataFrame()
cfg = load_config()
trades_df = load_trades()
notes_list = load_notes()
active_nba_players = sorted(players.get_active_players(), key=lambda x: x["full_name"])
nba_teams = sorted(teams.get_teams(), key=lambda x: x["full_name"])
st.title("🏆 All-Sports & Kalshi Research Desk")
st.caption("NBA • NFL • MLB • NHL • College • Live Stadium Weather • Matchup Splits • Risk Management")
tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs(
[
"🌦️ Slate & Weather",
"🔬 NBA Defense Lab",
"🛡️ Risk & Filter",
"🧮 Kalshi Fees",
"💰 70/30 Bankroll",
"📝 Split Notes",
]
)
with tab1:
st.subheader("Live Multi-Sport Slate, Stadium Weather & Injuries")
c_top1, c_top2 = st.columns([2, 1])
selected_sport = c_top1.selectbox("Select Sport", list(SPORT_ENDPOINTS.keys()), index=0)
if c_top2.button("🔄 Refresh Live Data"):
st.cache_data.clear()
st.rerun()
st.markdown(f"#### {selected_sport} Games, Lines & Automatic Stadium Weather")
slate_df = fetch_sport_slate(selected_sport)
st.dataframe(slate_df, use_container_width=True, hide_index=True)
with st.expander("🌤️ Custom City / College Stadium Weather Lookup"):
w1, w2 = st.columns([3, 1])
city_query = w1.text_input("Enter City or College Town", placeholder="e.g., Ann Arbor, Tuscaloosa, Green Bay")
if w2.button("Check Weather") and city_query:
try:
geo = requests.get(
"open-meteo.com",
params={"name": city_query, "count": 1},
timeout=8,
).json()
results = geo.get("results", [])
if results:
loc = results[0]
w_report = fetch_stadium_weather(loc["latitude"], loc["longitude"])
st.info(f"{loc['name']}, {loc.get('admin1', '')}: {w_report}")
else:
st.warning("Location not found. Try entering just the city name.")
except Exception as e:
st.error(f"Weather lookup failed: {e}")
col_i1, col_i2 = st.columns(2)
with col_i1:
st.markdown(f"#### {selected_sport} Live Injury Report")
inj_df = fetch_sport_injuries(selected_sport)
inj_filter = st.text_input("Filter Injuries", placeholder="Team or player name...")
if not inj_df.empty and "Team" in inj_df.columns and inj_filter:
mask = inj_df.apply(lambda r: inj_filter.lower() in f"{r['Team']} {r['Player']}".lower(), axis=1)
inj_df = inj_df[mask]
st.dataframe(inj_df, use_container_width=True, hide_index=True)
with col_i2:
st.markdown("#### Live Kalshi Open Markets")
k_search = st.text_input("Search Kalshi Markets", placeholder="e.g., NBA, NFL, MLB, BTC, ETH...")
st.dataframe(fetch_kalshi_markets(k_search), use_container_width=True, hide_index=True)
with tab2:
st.subheader("NBA Matchup vs. Defense & With/Without Teammate Splits")
season_choice = st.selectbox("NBA Season", ["2026-27", "2025-26"], index=0)
cp1, cp2, cp3 = st.columns(3)
player_names = [p["full_name"] for p in active_nba_players]
def_idx = player_names.index("Josh Hart") if "Josh Hart" in player_names else 0
sel_player = cp1.selectbox("1. Target Player", player_names, index=def_idx)
team_abbrs = ["All Opponents"] + [f"{t['abbreviation']} - {t['full_name']}" for t in nba_teams]
sel_opp = cp2.selectbox("2. Filter vs. Defense", team_abbrs)
tm_opts = ["None"] + [n for n in player_names if n != sel_player]
def_tm = tm_opts.index("OG Anunoby") if "OG Anunoby" in tm_opts else 0
sel_tm = cp3.selectbox("3. Teammate On/Off Split", tm_opts, index=def_tm)
target_p = next(p for p in active_nba_players if p["full_name"] == sel_player)
logs = fetch_nba_player_logs(target_p["id"], season=season_choice)
if logs.empty:
st.warning(f"No game logs found for {sel_player} in {season_choice}.")
else:
l10 = logs.head(10)
m1, m2, m3, m4, m5 = st.columns(5)
m1.metric("Season PTS (L10)", f"{logs['PTS'].mean():.1f}", f"L10: {l10['PTS'].mean():.1f}")
m2.metric("Season REB (L10)", f"{logs['REB'].mean():.1f}", f"L10: {l10['REB'].mean():.1f}")
m3.metric("Season AST (L10)", f"{logs['AST'].mean():.1f}", f"L10: {l10['AST'].mean():.1f}")
m4.metric("Season PRA (L10)", f"{logs['PRA'].mean():.1f}", f"L10: {l10['PRA'].mean():.1f}")
m5.metric("Avg Minutes (L10)", f"{logs['MIN_NUM'].mean():.1f}", f"L10: {l10['MIN_NUM'].mean():.1f}")
if sel_opp != "All Opponents":
opp_code = sel_opp.split(" - ")[0]
vs_opp = logs[logs["OPP"] == opp_code]
st.markdown(f"#### Head-to-Head vs. {sel_opp}")
if vs_opp.empty:
st.info(f"{sel_player} has not faced {opp_code} yet in {season_choice}.")
else:
st.dataframe(
vs_opp[["GAME_DATE", "MATCHUP", "WL", "MIN", "PTS", "REB", "AST", "PRA"]],
use_container_width=True,
hide_index=True,
)
if sel_tm != "None":
tm_obj = next(p for p in active_nba_players if p["full_name"] == sel_tm)
tm_logs = fetch_nba_player_logs(tm_obj["id"], season=season_choice)
st.markdown(f"#### With vs. Without {sel_tm}")
if not tm_logs.empty:
tm_games = set(tm_logs["Game_ID"].tolist())
w_tm = logs[logs["Game_ID"].isin(tm_games)]
wo_tm = logs[~logs["Game_ID"].isin(tm_games)]
tm_df = pd.DataFrame(
[
{
"Scenario": f"WITH {sel_tm} ({len(w_tm)} GP)",
"MIN": round(w_tm["MIN_NUM"].mean(), 1) if not w_tm.empty else 0,
"PTS": round(w_tm["PTS"].mean(), 1) if not w_tm.empty else 0,
"REB": round(w_tm["REB"].mean(), 1) if not w_tm.empty else 0,
"AST": round(w_tm["AST"].mean(), 1) if not w_tm.empty else 0,
"PRA": round(w_tm["PRA"].mean(), 1) if not w_tm.empty else 0,
},
{
"Scenario": f"WITHOUT {sel_tm} ({len(wo_tm)} GP)",
"MIN": round(wo_tm["MIN_NUM"].mean(), 1) if not wo_tm.empty else 0,
"PTS": round(wo_tm["PTS"].mean(), 1) if not wo_tm.empty else 0,
"REB": round(wo_tm["REB"].mean(), 1) if not wo_tm.empty else 0,
"AST": round(wo_tm["AST"].mean(), 1) if not wo_tm.empty else 0,
"PRA": round(wo_tm["PRA"].mean(), 1) if not wo_tm.empty else 0,
},
]
)
st.dataframe(tm_df, use_container_width=True, hide_index=True)
st.divider()
st.subheader("NBA Team Defense & Pace Rankings")
st.dataframe(fetch_nba_defense_stats(season=season_choice), use_container_width=True, hide_index=True)
with tab3:
st.subheader("Low-to-High Risk Management Framework")
risk_table = pd.DataFrame(
[
{
"Risk Tier": "🟢 Low Risk (Core Foundation)",
"Setup Criteria": "Single straight play; 5/5 checklist; clear weather (or indoor); confirmed starter; Maker limit order",
"Unit Size": "1.0 Unit (2.0% - 2.5% of bucket)",
"Daily Cap": "Max 3 plays/day",
},
{
"Risk Tier": "🟡 Medium Risk (Standard Edge)",
"Setup Criteria": "4/5 checklist (e.g., moderate wind 10-14 mph or 2-leg correlated combo); 15-min scalp (+12¢ target)",
"Unit Size": "0.5 to 0.75 Unit (1.25% - 1.75% of bucket)",
"Daily Cap": "Max 2 medium plays/day",
},
{
"Risk Tier": "🔴 High Risk (Speculative / Lotto)",
"Setup Criteria": "3+ leg combos, high-wind/rain outdoor games (15+ mph), bench props, or final-2-min 15-min holds",
"Unit Size": "0.25 Unit (0.5% - 0.75% of bucket)",
"Daily Cap": "Max 1 high-risk play/day",
},
]
)
st.dataframe(risk_table, use_container_width=True, hide_index=True)
st.divider()
st.subheader("Pre-Trade Conviction & Weather Grader")
c1, c2 = st.columns(2)
with c1:
mode = st.radio(
"Market Category",
["Indoor Sport (NBA/NHL/NCAAB)", "Outdoor Sport (NFL/MLB/NCAAF)", "15-Min Contract"],
horizontal=True,
)
if mode == "Outdoor Sport (NFL/MLB/NCAAF)":
chk1 = st.checkbox("Stadium weather verified: Wind < 15 mph & no heavy rain/snow")
chk2 = st.checkbox("Line sits at or below season median / verified injury usage boost")
chk3 = st.checkbox("Opponent defense ranks bottom-15 against this position/stat")
chk4 = st.checkbox("Confirmed starter/lineup spot checked within 45 mins of start")
chk5 = st.checkbox("Single straight play at flat unit size (not chasing)")
elif mode == "Indoor Sport (NBA/NHL/NCAAB)":
chk1 = st.checkbox("Line sits at or below season median / verified without-teammate split")
chk2 = st.checkbox("Starter role with secure minutes/ice-time (no blowout sit risk)")
chk3 = st.checkbox("Opponent defense/pace ranks favorable for this stat")
chk4 = st.checkbox("Injury report verified within 30 mins of start")
chk5 = st.checkbox("Entered pre-game at flat unit size (no mid-game chasing)")
else:
chk1 = st.checkbox("Using Limit Order near midpoint (avoiding wide spread taker fee)")
chk2 = st.checkbox("At least 4+ minutes left on the 15-minute clock")
chk3 = st.checkbox("Take-profit (+10¢ to +15¢) & mental stop defined before entry")
chk4 = st.checkbox("Daily 15-min loss count is below 3-loss session stop")
chk5 = st.checkbox("Position size is strictly 1 flat unit (no doubling up)")
score = sum([chk1, chk2, chk3, chk4, chk5])
with c2:
st.metric("Setup Score", f"{score} / 5")
if score == 5:
st.success("🟢 LOW RISK TIER (1.0 Unit): Clean setup across weather, role, and price.")
elif score == 4:
st.warning("🟡 MEDIUM RISK TIER (0.5–0.75 Unit): 1 flag—trim stake size slightly.")
else:
st.error("🔴 HIGH RISK / SKIP: Fails core filters. Pass or cap at 0.25U.")
with tab4:
st.subheader("Kalshi Fee, Scalp & Combo Calculator")
calc_mode = st.radio("Calculator Mode", ["Single / 15-Min Scalp", "Multi-Leg Combo"], horizontal=True)
if calc_mode == "Single / 15-Min Scalp":
ca, cb, cc = st.columns(3)
with ca:
entry_c = st.slider("Entry Price (¢)", 5, 95, 50)
stake_d = st.number_input("Target Dollar Stake ($)", min_value=1.0, value=2.50, step=0.50)
with cb:
ord_type = st.selectbox("Order Type", ["Taker (Market / Instant)", "Maker (Resting Limit - 0% Fee)"])
ex_mode = st.selectbox("Exit Plan", ["Hold to Expiration ($1.00)", "Scalp Out Early"])
with cc:
scalp_c = st.slider("Scalp Exit Price (¢)", 5, 99, min(99, entry_c + 15))
contracts = max(1, int(stake_d // (entry_c / 100.0)))
actual_cost = round(contracts * (entry_c / 100.0), 2)
is_maker = "Maker" in ord_type
fee_in = kalshi_fee(contracts, entry_c, is_maker=is_maker)
if ex_mode == "Hold to Expiration ($1.00)":
gross_win = round(contracts * 1.00 - actual_cost, 2)
fee_out = 0.0
else:
gross_win = round(contracts * ((scalp_c - entry_c) / 100.0), 2)
fee_out = kalshi_fee(contracts, scalp_c, is_maker=is_maker)
tot_fee = round(fee_in + fee_out, 2)
net_win = round(gross_win - tot_fee, 2)
net_loss = round(actual_cost + fee_in, 2)
be_rate = (net_loss / (net_win + net_loss) * 100) if (net_win + net_loss) > 0 else 100.0
m1, m2, m3, m4 = st.columns(4)
m1.metric("Contracts & Cost", f"{contracts} @ ${actual_cost:.2f}")
m2.metric("Total Kalshi Fees", f"${tot_fee:.2f}")
m3.metric("Net Profit (If Hit)", f"+${net_win:.2f}")
m4.metric("Break-Even Win %", f"{be_rate:.1f}%")
else:
n_legs = st.slider("Number of Combo Legs", 2, 5, 3)
c_stake = st.number_input("Combo Stake ($)", min_value=1.0, value=2.50, step=0.50)
cols = st.columns(n_legs)
probs = []
for i, col in enumerate(cols):
with col:
pv = st.number_input(f"Leg {i+1} Price (¢)", 5, 95, 58, key=f"c_leg_{i}")
probs.append(pv / 100.0)
comb_p = 1.0
for p in probs:
comb_p *= p
est_pay = round(c_stake / comb_p, 2) if comb_p > 0 else 0.0
r1, r2 = st.columns(2)
r1.metric("Combined Implied Odds", f"{comb_p * 100:.1f}%")
r2.metric("Est. Gross Payout", f"${est_pay:.2f}")
with tab5:
st.subheader("70/30 Bankroll & All-Sports Trade Log")
with st.expander("⚙️ Configure Bankroll & Risk Appetite"):
s1, s2, s3 = st.columns(3)
new_bank = s1.number_input("Starting Bankroll ($)", min_value=5.0, value=float(cfg["total_bankroll"]), step=5.0)
new_sp_pct = s2.slider("All-Sports Bucket %", 50, 90, int(cfg["sports_pct"]))
risk_mode = s3.selectbox(
"Overall Risk Mode",
["Conservative (Low Risk)", "Balanced (Medium Risk)", "Aggressive (High Risk)"],
index=["Conservative (Low Risk)", "Balanced (Medium Risk)", "Aggressive (High Risk)"].index(
cfg.get("risk_profile", "Balanced (Medium Risk)")
),
)
if st.button("Save Bankroll Config"):
cfg["total_bankroll"] = new_bank
cfg["sports_pct"] = new_sp_pct
cfg["short_pct"] = 100 - new_sp_pct
cfg["risk_profile"] = risk_mode
save_config(cfg)
st.rerun()
unit_mult = 0.015 if "Conservative" in cfg["risk_profile"] else (0.025 if "Balanced" in cfg["risk_profile"] else 0.04)
sh_pnl = trades_df.loc[trades_df["Sport / Bucket"] == "15-Min", "Net P&L ($)"].sum() if not trades_df.empty else 0.0
sp_pnl = trades_df.loc[trades_df["Sport / Bucket"] != "15-Min", "Net P&L ($)"].sum() if not trades_df.empty else 0.0
sp_bal = round(cfg["total_bankroll"] * (cfg["sports_pct"] / 100.0) + sp_pnl, 2)
sh_bal = round(cfg["total_bankroll"] * (cfg["short_pct"] / 100.0) + sh_pnl, 2)
low_u = round(sp_bal * unit_mult, 2)
med_u = round(low_u * 0.65, 2)
high_u = round(low_u * 0.30, 2)
sh_unit = round(sh_bal * 0.05, 2)
b1, b2, b3, b4 = st.columns(4)
b1.metric("Total Bankroll", f"${sp_bal + sh_bal:.2f}", f"{sp_pnl + sh_pnl:+.2f}")
b2.metric("All-Sports Bucket (70%)", f"${sp_bal:.2f}", f"Low Risk 1U: ${low_u:.2f}")
b3.metric("Med / High Risk Stakes", f"${med_u:.2f} / ${high_u:.2f}", "0.65U / 0.30U")
b4.metric("15-Min Bucket (30%)", f"${sh_bal:.2f}", f"1U: ${sh_unit:.2f} | Stop: -${sh_unit*3:.2f}")
today_str = datetime.now().strftime("%Y-%m-%d")
if not trades_df.empty:
today_sh_losses = len(
trades_df[
(trades_df["Date"] == today_str)
& (trades_df["Sport / Bucket"] == "15-Min")
& (trades_df["Status"].isin(["Loss", "Scalp Loss"]))
]
)
if today_sh_losses >= 3:
st.error("🚨 15-MIN DAILY STOP HIT (3 LOSSES): Lock 15-minute trading until tomorrow.")
st.markdown("### Log Trade")
with st.form("log_trade_v3", clear_on_submit=True):
f1, f2, f3, f4 = st.columns(4)
t_bucket = f1.selectbox("Sport / Bucket", ["NBA", "NFL", "MLB", "NHL", "College", "15-Min"])
t_tier = f2.selectbox("Risk Tier", ["Low Risk (1U)", "Medium Risk (0.65U)", "High Risk (0.3U)"])
t_market = f3.text_input("Market / Player", placeholder="e.g., Bills -3 or Josh Hart 25+ PRA")
t_price = f4.number_input("Entry Price (¢)", 1, 99, 55)
f5, f6, f7, f8 = st.columns(4)
t_contracts = f5.number_input("Contracts", 1, 500, 4)
t_status = f6.selectbox("Result", ["Win", "Loss", "Scalp Win", "Scalp Loss"])
t_exit = f7.number_input("Exit Price (¢) (100=Win, 0=Loss)", 0, 100, 100)
t_why = f8.text_input("Edge / Weather Note", placeholder="e.g., Calm wind, starter out")
if st.form_submit_button("Save Trade") and t_market:
stake = round(t_contracts * (t_price / 100.0), 2)
fee_in = kalshi_fee(t_contracts, t_price)
fee_out = kalshi_fee(t_contracts, t_exit) if t_exit not in (0, 100) else 0.0
tot_f = round(fee_in + fee_out, 2)
gross = round(t_contracts * ((t_exit - t_price) / 100.0), 2)
net = round(gross - tot_f, 2)
new_row = pd.DataFrame(
[
{
"Date": today_str,
"Sport / Bucket": t_bucket,
"Risk Tier": t_tier,
"Market / Player": t_market,
"Entry (¢)": t_price,
"Contracts": t_contracts,
"Stake ($)": stake,
"Fees ($)": tot_f,
"Status": t_status,
"Net P&L ($)": net,
"Why / Notes": t_why,
}
]
)
trades_df = pd.concat([new_row, trades_df], ignore_index=True)
save_trades(trades_df)
st.rerun()
if not trades_df.empty:
st.dataframe(trades_df, use_container_width=True, hide_index=True)
st.download_button(
"⬇️ Export Trade Log (CSV)",
data=trades_df.to_csv(index=False).encode("utf-8"),
file_name="kalshi_all_sports_trades.csv",
mime="text/csv",
)
with tab6:
st.subheader("All-Sports Split, Weather & Tendency Notebook")
c_n1, c_n2 = st.columns([1, 2])
sport_filter = c_n1.selectbox("Filter by Sport", ["All", "NBA", "NFL", "MLB", "NHL", "College", "15-Min"])
q_note = c_n2.text_input("Search Saved Notes", placeholder="Search player, wind, 1H, defense...")
for item in notes_list:
if sport_filter != "All" and item.get("sport", "NBA") != sport_filter:
continue
if q_note and q_note.lower() not in json.dumps(item).lower():
continue
with st.container(border=True):
st.markdown(f"[{item.get('sport', 'NBA')}] {item['player']} — {item['prop_type']} (Updated {item['updated']})")
st.write(f"Baseline: {item['season_avg']} | Peak Window / Condition: {item['best_window']}")
st.caption(item["tendency"])
with st.form("add_note_v3", clear_on_submit=True):
n0, n1, n2 = st.columns([1, 2, 2])
p_sport = n0.selectbox("Sport", ["NBA", "NFL", "MLB", "NHL", "College", "15-Min"])
p_name = n1.text_input("Player / Team / Rule", placeholder="e.g., Lamar Jackson (BAL)")
p_prop = n2.text_input("Prop / Market Category", placeholder="e.g., Rushing Yards in 15+ mph Wind")
n3, n4 = st.columns(2)
p_avg = n3.text_input("Season / Split Baseline", placeholder="e.g., 68.5 Rush YPG in Windy Games")
p_win = n4.text_input("Trigger / Weather Condition", placeholder="e.g., Outdoor wind >= 15 mph")
p_tend = st.text_area("Matchup, Defense & Weather Tendencies")
if st.form_submit_button("Save Note") and p_name:
notes_list.insert(
0,
{
"sport": p_sport,
"player": p_name,
"prop_type": p_prop,
"season_avg": p_avg,
"best_window": p_win,
"tendency": p_tend,
"updated": datetime.now().strftime("%Y-%m-%d"),
},
)
save_notes(notes_list)
st.rerun()