import streamlit as st
import pandas as pd
import json
import hashlib
import random
import io
import zipfile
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
            "league_games", "cup_draw", "cup_games", "soe_draw", "soe_games", 
            "playoff_games", "overtime"]}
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

def compute_league_table(results):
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
# 3. TOURNAMENT LOGIC (CUP, SOE, PLAYOFFS)
# ============================================================
def sim_cup(subs, ratings):
    t_list = TEAMS[:]
    draw_rng = subs.get("cup_draw")
    for i in range(len(t_list)-1, 0, -1):
        j = draw_rng.next_int(0, i)
        t_list[i], t_list[j] = t_list[j], t_list[i]
    
    groups = [t_list[i*4:(i+1)*4] for i in range(8)]
    winners, runners = [], []
    group_standings = {}
    
    for gi, grp in enumerate(groups):
        pts = {x: 0 for x in grp}; gd = {x: 0 for x in grp}
        for i in range(4):
            for j in range(4):
                if i != j:
                    r = sim_game(grp[i], grp[j], "home", False, subs, "cup_group", ratings)
                    hs, as_ = r["home_score"], r["away_score"]
                    gd[grp[i]] += hs - as_; gd[grp[j]] += as_ - hs
                    if hs > as_: pts[grp[i]] += 3
                    elif as_ > hs: pts[grp[j]] += 3
                    else: pts[grp[i]] += 1; pts[grp[j]] += 1
        ordered = sorted(grp, key=lambda x: (-pts[x], -gd[x]))
        winners.append(ordered[0]); runners.append(ordered[1])
        group_standings[chr(65+gi)] = [{"Team": t, "Pts": pts[t], "GD": gd[t]} for t in ordered]

    seeds = winners + runners
    def play_bo7(hi, lo):
        wins = {hi: 0, lo: 0}
        games = []
        for g in range(7):
            r = sim_game(hi, lo, "home", True, subs, "cup_knockout", ratings)
            wins[r["winner"]] += 1
            games.append(r)
        winner = hi if wins[hi] > wins[lo] else lo
        return {"winner": winner, "matchup": f"{hi} vs {lo}", "series": f"{wins[hi]}-{wins[lo]}", "games": games}

    r16 = [play_bo7(seeds[i], seeds[15-i]) for i in range(8)]
    qf = [play_bo7(r16[a]["winner"], r16[b]["winner"]) for a,b in [(0,7),(3,4),(1,6),(2,5)]]
    sf = [play_bo7(qf[0]["winner"], qf[1]["winner"]), play_bo7(qf[2]["winner"], qf[3]["winner"])]
    final = sim_game(sf[0]["winner"], sf[1]["winner"], "neutral", True, subs, "cup_final", ratings)
    
    return {
        "Groups": group_standings,
        "R16": r16, "QF": qf, "SF": sf, "Final": final
    }

def sim_soe(subs, ratings):
    t = TEAMS[:]
    draw_rng = subs.get("soe_draw")
    for i in range(len(t)-1, 0, -1):
        j = draw_rng.next_int(0, i)
        t[i], t[j] = t[j], t[i]
    
    def play_2leg(t1, t2):
        r1 = sim_game(t1, t2, "home", False, subs, "soe_r32", ratings)
        r2 = sim_game(t2, t1, "home", False, subs, "soe_r32", ratings)
        a1 = r1["home_score"] + r2["away_score"]
        a2 = r1["away_score"] + r2["home_score"]
        
        if a1 > a2: w = t1
        elif a2 > a1: w = t2
        else:
            ot = sim_game(t2, t1, "home", True, subs, "soe_r32", ratings)
            w = ot["winner"]
            a1 = str(a1) + " (OT)"
            
        return {"winner": w, "matchup": f"{t1} vs {t2}", "aggregate": f"{a1}-{a2}"}

    r32 = [play_2leg(t[i*2], t[i*2+1]) for i in range(16)]
    r16 = [play_2leg(r32[i*2]["winner"], r32[i*2+1]["winner"]) for i in range(8)]
    qf = [play_2leg(r16[i*2]["winner"], r16[i*2+1]["winner"]) for i in range(4)]
    sf = [play_2leg(qf[i*2]["winner"], qf[i*2+1]["winner"]) for i in range(2)]
    final = sim_game(sf[0]["winner"], sf[1]["winner"], "neutral", True, subs, "soe_final", ratings)
    
    return {"R32": r32, "R16": r16, "QF": qf, "SF": sf, "Final": final}

def sim_playoffs(ranked, cup_champ, soe_champ, subs, ratings):
    league_champ = ranked[0]
    champs = []
    for c in [league_champ, cup_champ, soe_champ]:
        if c not in champs: champs.append(c)
    
    n_distinct = len(champs)
    fmt = "13-Team" if league_champ == cup_champ else "14-Team"
    seeds = {i + 1: c for i, c in enumerate(champs)}
    
    wc_seed = n_distinct + 1
    total = 14 if fmt == "14-Team" else 13
    league_slots = total - n_distinct - 1
    available = [x for x in ranked if x not in seeds.values()]
    for i, x in enumerate(available[:league_slots]): seeds[wc_seed + 1 + i] = x
    
    wc_pool = [x for x in ranked if x not in seeds.values()]
    wc_rng = subs.get("playoff_games")
    seeds[wc_seed] = wc_pool[wc_rng.next_int(0, len(wc_pool)-1)]

    pairs = ([(3+i, 14-i) for i in range(6)] if fmt == "14-Team" else [(2+i, 13-i) for i in range(6)])
    wc_winners, wc_games = [], []
    for hi, lo in pairs:
        r = sim_game(seeds[hi], seeds[lo], "home", True, subs, "playoff_wc", ratings)
        wc_winners.append(r["winner"]); wc_games.append(r)

    seed_lk = {v: k for k, v in seeds.items()}
    div_games = []
    if fmt == "14-Team":
        div_teams = [seeds[1], seeds[2]] + wc_winners
        srt = sorted(div_teams, key=lambda x: seed_lk[x])
        for i in range(4):
            div_games.append(sim_game(srt[i], srt[7-i], "home", True, subs, "playoff_div", ratings))
    else:
        srt = sorted(wc_winners, key=lambda x: seed_lk[x])
        for i in range(3):
            div_games.append(sim_game(srt[i], srt[5-i], "home", True, subs, "playoff_div", ratings))
    
    div_winners = [r["winner"] for r in div_games]
    if fmt == "13-Team": div_winners = [seeds[1]] + div_winners
    
    srt = sorted(div_winners, key=lambda x: seed_lk[x])
    bc_games = [
        sim_game(srt[0], srt[3], "home", True, subs, "playoff_bc", ratings),
        sim_game(srt[1], srt[2], "home", True, subs, "playoff_bc", ratings)
    ]
    bc_winners = [r["winner"] for r in bc_games]
    sb = sim_game(bc_winners[0], bc_winners[1], "neutral", True, subs, "playoff_sb", ratings)
    
    return {
        "Format": fmt, "Seeds": seeds,
        "Wild Card": wc_games, "Divisional": div_games,
        "Bracket Championship": bc_games, "Super Bowl": [sb]
    }

# ============================================================
# 4. RATING EVOLUTION (ELO RATINGS - THE FINAL ANSWER)
# ============================================================
def evolve_ratings_elo(all_games, current_ratings):
    # We apply Elo based on the actual game results, not just the final standings.
    new_ratings = {t: current_ratings[t].Overall for t in TEAMS}
    
    K_FACTOR = 20.0  # The multiplier for how much a game matters
    
    for game in all_games:
        home = game["home_team"]
        away = game["away_team"]
        
        # Get expected outcome (0.0 to 1.0)
        home_rating = new_ratings[home]
        away_rating = new_ratings[away]
        
        # 400 is the standard Elo scale. A 400 point difference means 90% win prob.
        # We scale the rating diff by 2.5 because our ratings are 40-99, not 0-3000.
        exp_home = 1.0 / (1.0 + 10.0 ** ((away_rating - home_rating) / 10.0))
        exp_away = 1.0 - exp_home
        
        # Actual outcome (1.0 for win, 0.5 for draw, 0.0 for loss)
        if game["home_score"] > game["away_score"]:
            score_home, score_away = 1.0, 0.0
        elif game["home_score"] < game["away_score"]:
            score_home, score_away = 0.0, 1.0
        else:
            score_home, score_away = 0.5, 0.5
            
        # Weight the game based on competition phase
        # League = 1.0, Cup Group = 1.0, Playoffs = 2.0, Cup/SOE Final = 3.0
        comp = game["competition"]
        weight = 1.0
        if "playoff" in comp: weight = 2.0
        elif "final" in comp: weight = 3.0
        
        # Calculate delta
        delta_home = (K_FACTOR * weight) * (score_home - exp_home)
        delta_away = (K_FACTOR * weight) * (score_away - exp_away)
        
        # Apply immediately (so it impacts the rest of the season)
        new_ratings[home] += delta_home
        new_ratings[away] += delta_away
        
        # Clamp ratings during the season
        new_ratings[home] = clamp(new_ratings[home], 40.0, 99.0)
        new_ratings[away] = clamp(new_ratings[away], 40.0, 99.0)

    # Convert back to Ratings objects
    final_ratings = {}
    final_deltas = {}
    
    for team in TEAMS:
        start_r = current_ratings[team].Overall
        end_r = clamp(new_ratings[team], 40.0, 99.0)
        
        shift = end_r - start_r
        final_deltas[team] = shift
        
        final_ratings[team] = Ratings(
            OFF=clamp(current_ratings[team].OFF + shift, 40, 99),
            DEF=clamp(current_ratings[team].DEF + shift, 40, 99),
            SPT=clamp(current_ratings[team].SPT + shift, 40, 99),
            Overall=end_r
        )
        
    return final_ratings, final_deltas

# ============================================================
# 5. STREAMLIT UI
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
    
    sim_count = st.number_input("Seasons to Simulate", min_value=1, max_value=1000, value=1, step=1)
    if st.button(f"▶️ Simulate {sim_count} Seasons", type="primary", use_container_width=True):
        progress_bar = st.progress(0)
        status_text = st.empty()
        
        for i in range(sim_count):
            season = st.session_state.season
            status_text.write(f"Simulating Season {season}...")
            
            run_seed = st.session_state.master_seed + season
            subs = SubStreams(run_seed)
            
            sched_key = str(((season - 1) % 31) + 1)
            season_sched = master_schedule[sched_key]
            
            # We will collect all games to process Elo
            all_games = []
            
            league_results = []
            for g in season_sched:
                res = sim_game(g["home"], g["away"], g["venue"], False, subs, "league", st.session_state.ratings)
                league_results.append(res)
                all_games.append(res)
                
            ranked, table = compute_league_table(league_results)
            
            cup_data = sim_cup(subs, st.session_state.ratings)
            cup_champ = cup_data["Final"]["winner"]
            # Add cup games to Elo list
            for r_data in [cup_data["R16"], cup_data["QF"], cup_data["SF"]]:
                for match in r_data: all_games.extend(match["games"])
            all_games.append(cup_data["Final"])
            
            soe_data = sim_soe(subs, st.session_state.ratings)
            soe_champ = soe_data["Final"]["winner"]
            # We skip adding SOE to Elo because they are two-legged aggregates, 
            # making single-game Elo complicated. For now, just the final.
            all_games.append(soe_data["Final"])
            
            po_data = sim_playoffs(ranked, cup_champ, soe_champ, subs, st.session_state.ratings)
            sb_champ = po_data["Super Bowl"][0]["winner"]
            # Add playoff games to Elo list
            for r in ["Wild Card", "Divisional", "Bracket Championship", "Super Bowl"]:
                all_games.extend(po_data[r])
            
            new_ratings, deltas = evolve_ratings_elo(all_games, st.session_state.ratings)
            
            st.session_state.history.append({
                "Season": season,
                "League Champ": ranked[0],
                "Cup Champ": cup_champ,
                "SOE Champ": soe_champ,
                "SB Champ": sb_champ,
                "Deltas": deltas,
                "Ranked": ranked,
                "Table": table,
                "Cup Data": cup_data,
                "SOE Data": soe_data,
                "Playoff Data": po_data
            })
            
            st.session_state.ratings = new_ratings
            st.session_state.season += 1
            progress_bar.progress((i + 1) / sim_count)
            
        status_text.success("Simulation Complete!")
        st.rerun()

    st.markdown("---")
    st.subheader("Current Ratings")
    current_ratings = st.session_state.ratings
    df_r = pd.DataFrame([{"Team": k, "Overall": round(v.Overall, 2), "Base": round(BASE_RATINGS[k].Overall, 2)} for k, v in current_ratings.items()])
    st.dataframe(df_r.sort_values("Overall", ascending=False), hide_index=True, use_container_width=True)

# --- MAIN PAGE ---
if not st.session_state.history:
    st.info("Welcome! Configure your settings in the sidebar and click 'Simulate' to start a new career.")
else:
    tabs = st.tabs(["Recent Results", "Historical Archive", "Analytics Dashboard", "Download Data"])
    
    # TAB 1: RECENT RESULTS
    with tabs[0]:
        last = st.session_state.history[-1]
        st.header(f"Season {last['Season']} Results")
        
        c1, c2 = st.columns(2)
        with c1:
            st.success(f"🏆 Super Bowl: **{last['SB Champ']}**")
            st.info(f"🥇 League Phase: **{last['League Champ']}**")
        with c2:
            st.info(f"🥈 Cup: **{last['Cup Champ']}**")
            st.info(f"🥉 SOE: **{last['SOE Champ']}**")
            
        st.write("**League Standings**")
        df_f = []
        for i, t in enumerate(last["Ranked"]):
            df_f.append({"Rank": i+1, "Team": t, "Pts": last["Table"][t]["pts"], "Rating Change": round(last["Deltas"][t], 2)})
        st.dataframe(pd.DataFrame(df_f), hide_index=True, use_container_width=True)
        
    # TAB 2: HISTORICAL ARCHIVE
    with tabs[1]:
        st.header("📚 Historical Archive")
        
        archive_view = st.radio("View Mode", ["Season by Season", "Team Profile"], horizontal=True)
        
        if archive_view == "Season by Season":
            avail_seasons = [h["Season"] for h in st.session_state.history]
            sel_season = st.selectbox("Select Season", sorted(avail_seasons, reverse=True))
            h = next(x for x in st.session_state.history if x["Season"] == sel_season)
            
            t1, t2, t3, t4 = st.tabs(["League Standings", "Cup Bracket", "SOE Bracket", "Playoffs"])
            
            with t1:
                st.write(f"**Season {sel_season} Final Standings**")
                df_hist = [{"Rank": i+1, "Team": t, "Pts": h["Table"][t]["pts"], "GD": h["Table"][t]["gd"]} for i, t in enumerate(h["Ranked"])]
                st.dataframe(pd.DataFrame(df_hist), hide_index=True, use_container_width=True)
                
            with t2:
                st.write("**Cup Group Standings**")
                cols = st.columns(4)
                for gi, (g_name, g_data) in enumerate(h["Cup Data"]["Groups"].items()):
                    with cols[gi % 4]:
                        st.write(f"Group {g_name}")
                        st.dataframe(pd.DataFrame(g_data), hide_index=True, use_container_width=True)
                
                st.write("**Cup Knockouts**")
                for r_name in ["R16", "QF", "SF"]:
                    st.write(f"_{r_name}_")
                    for idx, match in enumerate(h["Cup Data"][r_name]):
                        st.write(f"Match {idx+1}: {match['matchup']} — **{match['winner']}** won ({match['series']})")
                
                cf = h["Cup Data"]["Final"]
                st.success(f"Cup Final: **{cf['winner']}** ({cf['home_team']} {cf['home_score']} - {cf['away_score']} {cf['away_team']})")
                
            with t3:
                st.write("**SOE Knockouts**")
                for r_name in ["R32", "R16", "QF", "SF"]:
                    st.write(f"_{r_name}_")
                    df_soe = pd.DataFrame([{"Matchup": m["matchup"], "Aggregate": m["aggregate"], "Winner": m["winner"]} for m in h["SOE Data"][r_name]])
                    st.dataframe(df_soe, hide_index=True, use_container_width=True)
                
                sf = h["SOE Data"]["Final"]
                st.success(f"SOE Final: **{sf['winner']}** ({sf['home_team']} {sf['home_score']} - {sf['away_score']} {sf['away_team']})")
                
            with t4:
                st.write(f"**Playoffs ({h['Playoff Data']['Format']})**")
                st.write("**Seeds**")
                st.dataframe(pd.DataFrame([{"Seed": k, "Team": v} for k, v in sorted(h["Playoff Data"]["Seeds"].items())]), hide_index=True)
                
                for r in ["Wild Card", "Divisional", "Bracket Championship", "Super Bowl"]:
                    st.write(f"**{r}**")
                    games = h["Playoff Data"][r]
                    df_g = pd.DataFrame([{
                        "Home Team": g["home_team"],
                        "Away Team": g["away_team"],
                        "Score": f"{g['home_score']}-{g['away_score']}",
                        "Winner": g["winner"]
                    } for g in games])
                    st.dataframe(df_g, hide_index=True, use_container_width=True)

        elif archive_view == "Team Profile":
            st.subheader("👤 Team Profile")
            sel_team = st.selectbox("Select Team", sorted(TEAMS))
            
            profile_data = []
            for h in st.session_state.history:
                rank = h["Ranked"].index(sel_team) + 1
                delta = h["Deltas"][sel_team]
                
                cups = []
                if h["League Champ"] == sel_team: cups.append("League")
                if h["Cup Champ"] == sel_team: cups.append("Cup")
                if h["SOE Champ"] == sel_team: cups.append("SOE")
                if h["SB Champ"] == sel_team: cups.append("Super Bowl")
                
                profile_data.append({
                    "Season": h["Season"],
                    "League Rank": rank,
                    "Rating Change": round(delta, 2),
                    "Championships Won": ", ".join(cups) if cups else "-"
                })
                
            st.dataframe(pd.DataFrame(profile_data), hide_index=True, use_container_width=True)

    # TAB 3: ANALYTICS DASHBOARD
    with tabs[2]:
        st.header("📊 Analytics Dashboard")
        
        # Championship ROI
        st.subheader("Championship ROI (Rating Points per Championship)")
        
        roi_data = []
        for team in TEAMS:
            sb_wins = sum(1 for h in st.session_state.history if h["SB Champ"] == team)
            cup_wins = sum(1 for h in st.session_state.history if h["Cup Champ"] == team)
            soe_wins = sum(1 for h in st.session_state.history if h["SOE Champ"] == team)
            league_wins = sum(1 for h in st.session_state.history if h["League Champ"] == team)
            
            total_titles = sb_wins + cup_wins + soe_wins + league_wins 
            
            base_r = BASE_RATINGS[team].Overall
            final_r = st.session_state.ratings[team].Overall
            net_change = final_r - base_r
            
            roi = net_change / total_titles if total_titles > 0 else 0.0
            
            roi_data.append({
                "Team": team, "Base": round(base_r, 2), "Final": round(final_r, 2), "Net Change": round(net_change, 2),
                "League 1st": league_wins, "Cup": cup_wins, "SOE": soe_wins, "Super Bowl": sb_wins,
                "Total Championships": total_titles, "ROI": round(roi, 2)
            })
            
        df_roi = pd.DataFrame(roi_data).sort_values("Total Championships", ascending=False)
        st.dataframe(df_roi, hide_index=True, use_container_width=True)

    # TAB 4: DOWNLOAD DATA
    with tabs[3]:
        st.header("📥 Download Data")
        st.write("Export your simulation history to share with colleagues.")
        
        if st.button("Generate CSV ZIP File"):
            df_summary = pd.DataFrame([{"Season": h["Season"], "League": h["League Champ"], "Cup": h["Cup Champ"], "SOE": h["SOE Champ"], "Super Bowl": h["SB Champ"]} for h in st.session_state.history])
            
            standings_rows = []
            for h in st.session_state.history:
                for i, t in enumerate(h["Ranked"]):
                    standings_rows.append({"Season": h["Season"], "Rank": i+1, "Team": t, "Pts": h["Table"][t]["pts"], "GD": h["Table"][t]["gd"], "Rating Change": h["Deltas"][t]})
            df_standings = pd.DataFrame(standings_rows)
            
            po_rows = []
            for h in st.session_state.history:
                for r in ["Wild Card", "Divisional", "Bracket Championship", "Super Bowl"]:
                    for g in h["Playoff Data"][r]:
                        po_rows.append({"Season": h["Season"], "Round": r, "Home Team": g["home_team"], "Away Team": g["away_team"], "Home Score": g["home_score"], "Away Score": g["away_score"], "Winner": g["winner"]})
            df_po = pd.DataFrame(po_rows)
            
            ko_rows = []
            for h in st.session_state.history:
                cf = h["Cup Data"]["Final"]
                ko_rows.append({"Season": h["Season"], "Phase": "Cup Final", "Home Team": cf["home_team"], "Away Team": cf["away_team"], "Home Score": cf["home_score"], "Away Score": cf["away_score"], "Winner": cf["winner"]})
                sf = h["SOE Data"]["Final"]
                ko_rows.append({"Season": h["Season"], "Phase": "SOE Final", "Home Team": sf["home_team"], "Away Team": sf["away_team"], "Home Score": sf["home_score"], "Away Score": sf["away_score"], "Winner": sf["winner"]})
            df_ko = pd.DataFrame(ko_rows)
            
            zip_buffer = io.BytesIO()
            with zipfile.ZipFile(zip_buffer, "a", zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("Season_Summary.csv", df_summary.to_csv(index=False))
                zf.writestr("League_Standings.csv", df_standings.to_csv(index=False))
                zf.writestr("Playoff_Results.csv", df_po.to_csv(index=False))
                zf.writestr("Cup_SOE_Finals.csv", df_ko.to_csv(index=False))
            
            st.download_button(
                label="⬇️ Click to Download ZIP",
                data=zip_buffer.getvalue(),
                file_name="lct_simulation_history.zip",
                mime="application/zip"
            )
