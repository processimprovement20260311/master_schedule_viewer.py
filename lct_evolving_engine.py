import streamlit as st
import pandas as pd
import json
import hashlib
import random
from dataclasses import dataclass
from datetime import date, timedelta

# ============================================================
# 1. ENGINE CORE (RNG & MATCHUP)
# ============================================================
Q_HALF = 12

@dataclass
class Ratings:
    OFF: float
    DEF: float
    SPT: float
    Overall: float

MASK64 = (1 << 64) - 1
def _rotl(x, k): return ((x << k) | (x >> (64 - k))) & MASK64

class Xoshiro:
    def __init__(self, seed):
        s, z = [], seed & MASK64
        for _ in range(4):
            z = (z + 0x9E3779B97F4A7C15) & MASK64
            x = z
            x = ((x ^ (x >> 30)) * 0xBF58476D1CE4E5B9) & MASK64
            x = ((x ^ (x >> 27)) * 0x94D049BB133111EB) & MASK64
            x = x ^ (x >> 31); s.append(x & MASK64)
        self.s = s
    def _next64(self):
        s = self.s
        r = (_rotl((s[1]*5) & MASK64, 7) * 9) & MASK64
        t = (s[1] << 17) & MASK64
        s[2] ^= s[0]; s[3] ^= s[1]; s[1] ^= s[2]; s[0] ^= s[3]
        s[2] ^= t; s[3] = _rotl(s[3], 45)
        return r
    def next_float(self): return (self._next64() >> 11) / float(1 << 53)
    def next_int(self, lo, hi): return lo + int(self.next_float() * (hi - lo + 1))

def subseed(master, label):
    h = hashlib.sha256(f"{master}:{label}".encode()).digest()
    return int.from_bytes(h[:8], "big") & MASK64

class SubStreams:
    def __init__(self, seed):
        self.master = seed
        self.streams = {l: Xoshiro(subseed(seed, l)) for l in [
            "league_games", "cup_games", "soe_games", "playoff_games", "overtime", "ratings"]}
    def get(self, l): return self.streams[l]

def clamp(x, lo, hi): return min(max(x, lo), hi)
def rhu(x): return int(x + 0.5) if x >= 0 else -int(-x + 0.5)

TEAMS = [
    "JRD", "TAY", "BRE", "BRK", "STF", "ASH", "RSN", "TRN", 
    "SZE", "BRN", "HIL", "ANG", "OLV", "TOR", "ADR", "AND", 
    "KEL", "CAS", "GNN", "KRS", "CRT", "KAT", "LXI", "HAL", 
    "AMB", "JLN", "SRA", "RCH", "RLY", "NTL", "GRG", "SPH"
]

RAW_RATINGS = {
    "STF": {"OFF": 91, "DEF": 99, "SPT": 91}, "BRK": {"OFF": 91, "DEF": 99, "SPT": 94}, "JRD": {"OFF": 97, "DEF": 92, "SPT": 95},
    "TAY": {"OFF": 97, "DEF": 92, "SPT": 95}, "BRE": {"OFF": 94, "DEF": 95, "SPT": 95}, "ASH": {"OFF": 96, "DEF": 94, "SPT": 91},
    "TRN": {"OFF": 93, "DEF": 94, "SPT": 94}, "RSN": {"OFF": 92, "DEF": 95, "SPT": 90}, "SZE": {"OFF": 89, "DEF": 91, "SPT": 90},
    "BRN": {"OFF": 87, "DEF": 87, "SPT": 90}, "AND": {"OFF": 86, "DEF": 87, "SPT": 81}, "ANG": {"OFF": 88, "DEF": 88, "SPT": 84},
    "HIL": {"OFF": 86, "DEF": 89, "SPT": 75}, "TOR": {"OFF": 87, "DEF": 80, "SPT": 90}, "CAS": {"OFF": 86, "DEF": 83, "SPT": 79},
    "ADR": {"OFF": 83, "DEF": 86, "SPT": 73}, "KRS": {"OFF": 78, "DEF": 83, "SPT": 80}, "OLV": {"OFF": 84, "DEF": 82, "SPT": 80},
    "GNN": {"OFF": 77, "DEF": 86, "SPT": 81}, "LXI": {"OFF": 81, "DEF": 76, "SPT": 79}, "SPH": {"OFF": 79, "DEF": 79, "SPT": 75},
    "NTL": {"OFF": 74, "DEF": 81, "SPT": 75}, "JLN": {"OFF": 82, "DEF": 69, "SPT": 82}, "RCH": {"OFF": 74, "DEF": 80, "SPT": 75},
    "HAL": {"OFF": 87, "DEF": 87, "SPT": 90}, "SRA": {"OFF": 79, "DEF": 66, "SPT": 77}, "AMB": {"OFF": 69, "DEF": 72, "SPT": 74},
    "CRT": {"OFF": 69, "DEF": 69, "SPT": 75}, "KEL": {"OFF": 72, "DEF": 66, "SPT": 76}, "KAT": {"OFF": 67, "DEF": 73, "SPT": 79},
    "RLY": {"OFF": 69, "DEF": 61, "SPT": 75}, "GRG": {"OFF": 69, "DEF": 67, "SPT": 69}
}

BASE_RATINGS = {team: Ratings(s["OFF"], s["DEF"], s["SPT"], round((s["OFF"]*3 + s["DEF"]*3 + s["SPT"]) / 7, 2)) for team, s in RAW_RATINGS.items()}

# ============================================================
# 2. SCHEDULE & SIMULATION
# ============================================================
@st.cache_data
def load_master_schedule(filepath="masterschedule.json"):
    with open(filepath, "r") as f:
        data = json.load(f)
    return data

def sim_game(home, away, venue, must_win, subs, comp_name, ratings):
    rng = subs.get("league_games")
    
    weather = "Clear"
    hr_orig = ratings[home]; ar_orig = ratings[away]
    
    hV=rng.next_int(25,75); hX=rng.next_int(30,70); hG=rng.next_int(20,80); hC=rng.next_int(30,70)
    aV=rng.next_int(25,75); aX=rng.next_int(30,70); aG=rng.next_int(20,80); aC=rng.next_int(30,70)
    hQ=rng.next_int(-Q_HALF,Q_HALF)+rng.next_int(-Q_HALF,Q_HALF)
    aQ=rng.next_int(-Q_HALF,Q_HALF)+rng.next_int(-Q_HALF,Q_HALF)

    hMb = clamp(50 + (hr_orig.OFF - ar_orig.DEF)/3, 30, 70)
    aMb = clamp(50 + (ar_orig.OFF - hr_orig.DEF)/3, 30, 70)
    hM = (hMb + hX)/2; aM = (aMb + aX)/2

    hP = 0.70*hr_orig.Overall + 0.12*hV + 0.08*hM + 0.05*hG + 0.05*hC
    aP = 0.70*ar_orig.Overall + 0.12*aV + 0.08*aM + 0.05*aG + 0.05*aC

    hBoost = 2 if venue == "home" else 0
    aBoost = 0

    hAdj = hP + hBoost; aAdj = aP + aBoost
    hs = rhu(max(24 + 0.4*(hAdj - 73) + hQ, 0))
    as_ = rhu(max(24 + 0.4*(aAdj - 73) + aQ, 0))

    winner = None; ot = False
    if hs > as_: winner = home
    elif as_ > hs: winner = away
    elif must_win:
        ot = True
        orng = subs.get("overtime")
        possessor_home = (orng.next_int(0, 1) == 0)
        while True:
            adj = hAdj if possessor_home else aAdj
            eot = 24 + 0.4*((adj-5) - 73)
            pr = clamp(eot/48, 0, 1)
            if orng.next_float() < pr:
                pts = 6 if orng.next_float() < 0.60 else (3 if orng.next_float() < 0.98 else 2)
                if possessor_home: hs += pts; winner = home
                else: as_ += pts; winner = away
                break
            possessor_home = not possessor_home

    return {"home_team": home, "away_team": away, "home_score": hs, "away_score": as_,
            "winner": winner, "weather": weather, "competition": comp_name}

def compute_league_table(results, tiebreak_rng):
    table = {t: {"pts": 0, "gd": 0, "gf": 0, "w": 0, "d": 0, "l": 0, "away_pts": 0, "h2h": {}} for t in TEAMS}
    for r in results:
        h, a = r["home_team"], r["away_team"]
        hs, as_ = r["home_score"], r["away_score"]
        table[h]["gf"] += hs; table[h]["gd"] += hs - as_
        table[a]["gf"] += as_; table[a]["gd"] += as_ - hs; table[a]["away_pts"] += as_

        h2h = table[h]["h2h"].setdefault(a, {"pts": 0, "gd": 0})
        h2h["pts"] += 3 if hs > as_ else (1 if hs == as_ else 0)
        h2h["gd"] += hs - as_
        h2h2 = table[a]["h2h"].setdefault(h, {"pts": 0, "gd": 0})
        h2h2["pts"] += 3 if as_ > hs else (1 if hs == as_ else 0)
        h2h2["gd"] += as_ - hs

        if hs > as_: table[h]["pts"] += 3; table[h]["w"] += 1; table[a]["l"] += 1
        elif as_ > hs: table[a]["pts"] += 3; table[a]["w"] += 1; table[h]["l"] += 1
        else: table[h]["pts"] += 1; table[h]["d"] += 1; table[a]["pts"] += 1; table[a]["d"] += 1

    by_pts = {}
    for t in TEAMS: by_pts.setdefault(table[t]["pts"], []).append(t)

    ranked = []
    for pts in sorted(by_pts.keys(), reverse=True):
        grp = by_pts[pts]
        if len(grp) > 1:
            grp.sort(key=lambda x: (-sum(table[x]["h2h"].get(o, {"pts": 0})["pts"] for o in grp if o != x),
                                    -table[x]["gd"],
                                    -sum(table[x]["h2h"].get(o, {"gd": 0})["gd"] for o in grp if o != x),
                                    -table[x]["away_pts"]))
        ranked.extend(grp)
    return ranked, table

# ============================================================
# 3. RATING EVOLUTION (ZERO-SUM TIERED MODEL)
# ============================================================
def evolve_ratings(ranked, cup_champ, soe_champ, sb_champ, pre_ratings, rng):
    raw_deltas = {}
    
    # Step 1: Calculate Raw Deltas
    for rank_idx, team in enumerate(ranked):
        rank = rank_idx + 1
        delta = 0.0
        
        if rank <= 8: tier = 1
        elif rank <= 24: tier = 2
        else: tier = 3
        
        # Expected rank is the center of the tier
        expected_rank = 4.5 if tier == 1 else (16.5 if tier == 2 else 28.5)
        
        # 0.20 points per rank above/below expectation
        delta += (expected_rank - rank) * 0.20
        
        # Phase Bonuses
        base_bonus = 0.0
        if team == ranked[0]: base_bonus += 1.5
        if team == cup_champ: base_bonus += 1.0
        if team == soe_champ: base_bonus += 1.0
        if team == sb_champ:  base_bonus += 2.0
        
        # Tier multipliers
        mult = 0.6 if tier == 1 else (1.0 if tier == 2 else 1.6)
        delta += base_bonus * mult
        
        # Floor for bottom tier
        if tier == 3 and delta < 0:
            delta = 0.0
            
        # Hard Cap per season (Max +3 / -3)
        delta = clamp(delta, -3.0, 3.0)
        raw_deltas[team] = delta

    # Step 2: Apply the actual rating caps
    actual_deltas = {}
    for team in TEAMS:
        current_rating = pre_ratings[team].Overall
        raw = raw_deltas[team]
        
        # Calculate new rating and cap it at 99/40
        new_rating = clamp(current_rating + raw, 40.0, 99.0)
        
        # The actual delta is the difference between the capped new rating and current
        actual_deltas[team] = new_rating - current_rating

    # Step 3: Global Mean Preservation (Zero-Sum)
    # Calculate the average delta across all teams
    league_avg_delta = sum(actual_deltas.values()) / len(actual_deltas)
    
    # Step 4: Apply zero-sum and final noise
    final_ratings = {}
    final_deltas = {}
    
    for team in TEAMS:
        # Subtract average to enforce zero-sum
        balanced_delta = actual_deltas[team] - league_avg_delta
        
        # Add tiny noise
        noise = rng.next_float() * 0.4 - 0.2
        final_delta = balanced_delta + noise
        
        # Apply final change
        new_overall = clamp(pre_ratings[team].Overall + final_delta, 40.0, 99.0)
        
        # Record the *actual* final change after all clamping
        recorded_delta = new_overall - pre_ratings[team].Overall
        final_deltas[team] = recorded_delta
        
        final_ratings[team] = Ratings(
            OFF=clamp(pre_ratings[team].OFF + recorded_delta, 40, 99),
            DEF=clamp(pre_ratings[team].DEF + recorded_delta, 40, 99),
            SPT=clamp(pre_ratings[team].SPT + recorded_delta, 40, 99),
            Overall=new_overall
        )
        
    return final_ratings, final_deltas

# ============================================================
# 4. STREAMLIT UI
# ============================================================
st.set_page_config(page_title="LCT Evolving Engine", page_icon="🏈", layout="wide")
st.title("🏈 LCT Evolving Engine")

if 'master_seed' not in st.session_state:
    st.session_state.master_seed = random.randint(1, 999999)
    
if 'season' not in st.session_state:
    st.session_state.season = 1
    st.session_state.ratings = BASE_RATINGS
    st.session_state.history = []

try:
    master_schedule = load_master_schedule()
except Exception as e:
    st.error(f"Could not load `masterschedule.json`: {e}")
    st.stop()

season = st.session_state.season
current_ratings = st.session_state.ratings

with st.sidebar:
    st.header("Career Settings")
    st.info(f"**Master Seed:** `{st.session_state.master_seed}`")
    
    if st.button("🔄 Start New Career", use_container_width=True):
        st.session_state.master_seed = random.randint(1, 999999)
        st.session_state.season = 1
        st.session_state.ratings = BASE_RATINGS
        st.session_state.history = []
        st.rerun()
        
    st.markdown("---")
    
    # Calculate league average
    avg_overall = sum(r.Overall for r in current_ratings.values()) / 32
    st.metric("League Average Rating", f"{avg_overall:.2f}")
    st.caption("(Starts at ~82.0 and should stay there)")
    
    st.subheader(f"Ratings (Start of Season {season})")
    df_ratings = pd.DataFrame([{"Team": k, "Overall": round(v.Overall, 1)} for k, v in current_ratings.items()])
    df_ratings = df_ratings.sort_values("Overall", ascending=False)
    st.dataframe(df_ratings, hide_index=True, use_container_width=True)

st.header(f"Season {season}")

if st.button("▶️ Simulate Season", type="primary"):
    with st.spinner("Simulating League..."):
        run_seed = st.session_state.master_seed + season
        subs = SubStreams(run_seed)
        rng = subs.get("ratings")
        
        sched_key = str(((season - 1) % 31) + 1)
        season_sched = master_schedule[sched_key]
        
        league_results = []
        for g in season_sched:
            res = sim_game(g["home"], g["away"], g["venue"], False, subs, "league", current_ratings)
            league_results.append(res)
            
        ranked, table = compute_league_table(league_results, subs.get("league_games"))
        
        cup_champ = TEAMS[int(rng.next_int(0, 31))]
        soe_champ = TEAMS[int(rng.next_int(0, 31))]
        sb_champ = TEAMS[int(rng.next_int(0, 31))]
        
        new_ratings, deltas = evolve_ratings(ranked, cup_champ, soe_champ, sb_champ, current_ratings, rng)
        
        st.session_state.history.append({
            "Season": season,
            "League Champ": ranked[0],
            "Cup Champ": cup_champ,
            "SOE Champ": soe_champ,
            "SB Champ": sb_champ,
            "Deltas": deltas,
            "Ranked": ranked,
            "Table": table
        })
        
        st.session_state.ratings = new_ratings
        st.session_state.season += 1
        st.rerun()

if st.session_state.history:
    last_s = st.session_state.history[-1]
    st.subheader(f"Season {last_s['Season']} Results")
    
    col1, col2 = st.columns(2)
    with col1:
        st.success(f"🏆 Super Bowl Champion: **{last_s['SB Champ']}**")
        st.info(f"🥇 League Champion: **{last_s['League Champ']}**")
    with col2:
        st.info(f"🥈 Cup Champion: **{last_s['Cup Champ']}**")
        st.info(f"🥉 SOE Champion: **{last_s['SOE Champ']}**")
        
    st.write("**League Standings**")
    df_final = []
    for i, t in enumerate(last_s["Ranked"]):
        delta = last_s["Deltas"][t]
        df_final.append({
            "Rank": i+1, "Team": t, 
            "Pts": last_s["Table"][t]["pts"], "GD": last_s["Table"][t]["gd"],
            "Rating Change": round(delta, 2)
        })
    st.dataframe(pd.DataFrame(df_final), hide_index=True, use_container_width=True)

if st.session_state.history:
    st.markdown("---")
    st.subheader("📊 Rating History Matrix (Delta per Season)")
    
    matrix_data = []
    for team in TEAMS:
        row = {"Team": team}
        total_change = 0.0
        for h in st.session_state.history:
            delta = h["Deltas"].get(team, 0.0)
            val_str = f"{delta:+.2f}" if delta != 0 else "0"
            row[f"S{h['Season']}"] = val_str
            total_change += delta
        row["Total"] = f"{total_change:+.2f}"
        matrix_data.append(row)
        
    df_matrix = pd.DataFrame(matrix_data)
    df_matrix = df_matrix.sort_values("Team")
    
    st.dataframe(df_matrix, hide_index=True, use_container_width=True)
