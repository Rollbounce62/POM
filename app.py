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
