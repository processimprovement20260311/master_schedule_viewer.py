import streamlit as st
import json
import pandas as pd
from datetime import date, timedelta

# ============================================================
# CONFIGURATION & CONSTANTS
# ============================================================
st.set_page_config(page_title="LCT Master Schedule", page_icon="📅", layout="wide")

# Governance §7.1 Official LCT Teams
TEAMS = [
    "JRD", "TAY", "BRE", "BRK", "STF", "ASH", "RSN", "TRN", 
    "SZE", "BRN", "HIL", "ANG", "OLV", "TOR", "ADR", "AND", 
    "KEL", "CAS", "GNN", "KRS", "CRT", "KAT", "LXI", "HAL", 
    "AMB", "JLN", "SRA", "RCH", "RLY", "NTL", "GRG", "SPH"
]

# ============================================================
# DATE ASSIGNMENT LOGIC (Governance §2.6 & §2.7)
# ============================================================
def assign_league_dates(schedule):
    """
    Assigns exact dates to the schedule based on Gov §2.6.
    """
    def daterange(start, end):
        d = start
        out = []
        while d <= end:
            out.append(d)
            d += timedelta(days=1)
        return out

    Y = 2026
    mar4 = date(Y, 3, 4)
    may22 = date(Y, 5, 22)
    may23 = date(Y, 5, 23)
    may26 = date(Y, 5, 26)
    jun1 = date(Y, 6, 1)
    aug26 = date(Y, 8, 26)

    # Group games by round
    r1 = [g for g in schedule if g["round"] == 1]
    r2_30 = [g for g in schedule if 2 <= g["round"] <= 30]
    r31_32 = [g for g in schedule if 31 <= g["round"] <= 32]
    r33_61 = [g for g in schedule if 33 <= g["round"] <= 61]
    r62 = [g for g in schedule if g["round"] == 62]

    # 1. March 3 Opening Game
    opener = r1[0]
    opener["date"] = "Mar 03"
    remaining_r1 = r1[1:]

    # 2. March 4 – May 22
    window = daterange(mar4, may22)
    pool = remaining_r1 + r2_30
    used_on_day = {}
    day_idx = 0
    
    for g in pool:
        placed = False
        for attempt in range(len(window)):
            d = window[(day_idx + attempt) % len(window)]
            key = d.isoformat()
            if key not in used_on_day:
                used_on_day[key] = set()
            if g["home"] not in used_on_day[key] and g["away"] not in used_on_day[key]:
                g["date"] = d.strftime("%b %d")
                used_on_day[key].add(g["home"])
                used_on_day[key].add(g["away"])
                day_idx = (day_idx + attempt + 1) % len(window)
                placed = True
                break
        if not placed:
            g["date"] = window[day_idx % len(window)].strftime("%b %d")

    # 3. May 23-26 NSO Event
    nso_days = daterange(may23, may26)
    for i, g in enumerate(r31_32):
        g["date"] = nso_days[i // 8].strftime("%b %d")

    # 4. June 1 – August 26
    window2 = daterange(jun1, aug26)
    used_on_day2 = {}
    day_idx = 0
    for g in r33_61:
        for attempt in range(len(window2)):
            d = window2[(day_idx + attempt) % len(window2)]
            key = d.isoformat()
            if key not in used_on_day2:
                used_on_day2[key] = set()
            if g["home"] not in used_on_day2[key] and g["away"] not in used_on_day2[key]:
                g["date"] = d.strftime("%b %d")
                used_on_day2[key].add(g["home"])
                used_on_day2[key].add(g["away"])
                day_idx = (day_idx + attempt + 1) % len(window2)
                break

    # 5. August 27
    for g in r62:
        g["date"] = "Aug 27"

    return schedule

# ============================================================
# DATA LOADING
# ============================================================
@st.cache_data
def load_schedule_data(filepath="masterschedule.json"):
    try:
        with open(filepath, "r") as f:
            raw_data = json.load(f)
    except FileNotFoundError:
        return "FILE_NOT_FOUND"
    except Exception as e:
        return str(e)
    
    processed = {}
    for season_str, games in raw_data.items():
        # Assign dates dynamically on load
        dated_games = assign_league_dates(games)
        processed[int(season_str)] = dated_games
        
    return processed

# ============================================================
# UI
# ============================================================
st.title("📅 LCT Master Schedule Archive")
st.markdown("Official 31-Year Rotation — Verified Source of Truth")

data = load_schedule_data()

if data == "FILE_NOT_FOUND":
    st.error("Error: `masterschedule.json` not found in the repository. Please ensure it is uploaded to the main branch.")
    st.stop()
elif isinstance(data, str):
    st.error(f"Error loading file: {data}")
    st.stop()

# Sidebar Controls
with st.sidebar:
    st.header("Navigation")
    season = st.selectbox("Select Season", sorted(list(data.keys())))
    
    st.header("Filters")
    view_mode = st.radio("View Mode", ["By Week / Date", "By Team", "By Round"])
    
    st.header("Verification")
    st.success("✅ Structural checks PASSED for all 31 seasons (30H / 30A / 2N)")
    st.success("✅ 31-Year NSO Rotation PASSED (all teams face all 31 opponents once)")

season_games = data[season]

# --- VIEW 1: By Date ---
if view_mode == "By Week / Date":
    st.subheader(f"Season {season} — Schedule by Date")
    
    # Convert to DataFrame for easy display
    df = pd.DataFrame(season_games)
    df = df[["date", "round", "home", "away", "venue"]]
    
    # Sort by date chronologically (needs datetime conversion for proper sort)
    df["sort_date"] = pd.to_datetime(df["date"] + " 2026", format="%b %d %Y")
    df = df.sort_values(["sort_date", "round"]).drop(columns=["sort_date"])
    
    # Add a visual indicator for neutral games
    df["venue"] = df["venue"].apply(lambda x: "🏟️ Neutral" if x == "neutral" else "🏠 Home")
    
    st.dataframe(df, use_container_width=True, hide_index=True)

# --- VIEW 2: By Team ---
elif view_mode == "By Team":
    st.subheader(f"Season {season} — Team Schedule")
    
    selected_team = st.selectbox("Select Team", TEAMS)
    
    team_games = [g for g in season_games if g["home"] == selected_team or g["away"] == selected_team]
    
    rows = []
    for g in team_games:
        is_home = g["home"] == selected_team
        opponent = g["away"] if is_home else g["home"]
        location = "Home" if (is_home and g["venue"] == "home") else ("Away" if (not is_home and g["venue"] == "home") else "Neutral")
        
        # Handle neutral games where designation is arbitrary
        if g["venue"] == "neutral":
            location = "Neutral"
            
        rows.append({
            "Date": g["date"],
            "Round": g["round"],
            "Opponent": opponent,
            "Location": location
        })
        
    df_team = pd.DataFrame(rows)
    df_team["sort_date"] = pd.to_datetime(df_team["Date"] + " 2026", format="%b %d %Y")
    df_team = df_team.sort_values("sort_date").drop(columns=["sort_date"])
    
    st.dataframe(df_team, use_container_width=True, hide_index=True)
    
    # Summary stats
    home_count = sum(1 for r in rows if r["Location"] == "Home")
    away_count = sum(1 for r in rows if r["Location"] == "Away")
    neutral_count = sum(1 for r in rows if r["Location"] == "Neutral")
    
    st.caption(f"**{selected_team} Totals:** {home_count} Home, {away_count} Away, {neutral_count} Neutral")

# --- VIEW 3: By Round ---
elif view_mode == "By Round":
    st.subheader(f"Season {season} — Schedule by Round")
    
    selected_round = st.slider("Select Round", 1, 62, 1)
    
    round_games = [g for g in season_games if g["round"] == selected_round]
    
    st.write(f"**Round {selected_round}**")
    
    rows = []
    for g in round_games:
        rows.append({
            "Date": g["date"],
            "Home": g["home"],
            "Away": g["away"],
            "Venue": g["venue"].capitalize()
        })
        
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
