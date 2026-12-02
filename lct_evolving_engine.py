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
            "league_games", "cup_draw", "cup_games", "soe_draw", "soe_games", 
            "playoff_games", "overtime", "ratings"]}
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

EXPECTED_RANKS = {}
sorted_teams = sorted(TEAMS, key=lambda t: BASE_RATINGS[t].Overall, reverse=True)
for i, team in enumerate(sorted_teams):
    EXPECTED_RANKS[team] = i + 1

BOTTOM_8 = set(sorted_teams[-8:])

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
# 3. BRACKET SIMULATION (CUP, SOE, PLAYOFFS)
# ============================================================
def sim_cup(subs, ratings):
    # Draw groups
    t_list = TEAMS[:]
    draw_rng = subs.get("cup_draw")
    for i in range(len(t_list)-1, 0, -1):
        j = draw_rng.next_int(0, i)
        t_list[i], t_list[j] = t_list[j], t_list[i]
    
    groups = [t_list[i*4:(i+1)*4] for i in range(8)]
    winners, runners = [], []
    for grp in groups:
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

    seeds = winners + runners
    def play_bo7(hi, lo):
        wins = {hi: 0, lo: 0}
        games = []
        for g in range(7):
            r = sim_game(hi, lo, "home", True, subs, "cup_knockout", ratings)
            wins[r["winner"]] += 1
            games.append(r)
        return (hi if wins[hi] > wins[lo] else lo), games

    r16_w = []
    for i in range(8):
        w, games = play_bo7(seeds[i], seeds[15-i])
        r16_w.append(w)
    qf_w = []
    for a, b in [(0,7), (3,4), (1,6), (2,5)]:
        w, games = play_bo7(r16_w[a], r16_w[b])
        qf_w.append(w)
    sf_w = []
    for i in range(2):
        w, games = play_bo7(qf_w[i*2], qf_w[i*2+1])
        sf_w.append(w)
    
    final = sim_game(sf_w[0], sf_w[1], "neutral", True, subs, "cup_final", ratings)
    return final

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
        if a1 > a2: return t1
        if a2 > a1: return t2
        # Tiebreaker OT
        ot = sim_game(t2, t1, "home", True, subs, "soe_r32", ratings)
        return ot["winner"]

    r32_w = [play_2leg(t[i*2], t[i*2+1]) for i in range(16)]
    r16_w = [play_2leg(r32_w[i*2], r32_w[i*2+1]) for i in range(8)]
    qf_w = [play_2leg(r16_w[i*2], r16_w[i*2+1]) for i in range(4)]
    sf_w = [play_2leg(qf_w[i*2], qf_w[i*2+1]) for i in range(2)]
    return sim_game(sf_w[0], sf_w[1], "neutral", True, subs, "soe_final", ratings)

def sim_playoffs(ranked, cup_champ, soe_champ, subs, ratings):
    league_champ = ranked[0]
    champs_in_order = []
    for c in [league_champ, cup_champ, soe_champ]:
        if c not in champs_in_order: champs_in_order.append(c)
    
    n_distinct = len(champs_in_order)
    fmt = "13-Team" if league_champ == cup_champ else "14-Team"
    seeds = {i + 1: c for i, c in enumerate(champs_in_order)}
    
    wc_seed = n_distinct + 1
    total = 14 if fmt == "14-Team" else 13
    league_slots = total - n_distinct - 1
    available = [x for x in ranked if x not in seeds.values()]
    for i, x in enumerate(available[:league_slots]): seeds[wc_seed + 1 + i] = x
    
    wc_pool = [x for x in ranked if x not in seeds.values()]
    wc_rng = subs.get("ratings")
    seeds[wc_seed] = wc_pool[wc_rng.next_int(0, len(wc_pool)-1)]

    # Wild Card
    pairs = ([(3+i, 14-i) for i in range(6)] if fmt == "14-Team" else [(2+i, 13-i) for i in range(6)])
    wc_winners = []
    wc_games = []
    for hi, lo in pairs:
        r = sim_game(seeds[hi], seeds[lo], "home", True, subs, "playoff_wc", ratings)
        wc_winners.append(r["winner"])
        wc_games.append(r)

    # Divisional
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
    
    # Bracket Championship
    srt = sorted(div_winners, key=lambda x: seed_lk[x])
    bc_games = [
        sim_game(srt[0], srt[3], "home", True, subs, "playoff_bc", ratings),
        sim_game(srt[1], srt[2], "home", True, subs, "playoff_bc", ratings)
    ]
    bc_winners = [r["winner"] for r in bc_games]
    
    sb = sim_game(bc_winners[0], bc_winners[1], "neutral", True, subs, "playoff_sb", ratings)
    
    return {
        "Seeds": seeds,
        "Wild Card": wc_games,
        "Divisional": div_games,
        "Bracket Championship": bc_games,
        "Super Bowl": [sb]
    }

# ============================================================
# 4. RATING EVOLUTION (BENCHMARK ANCHORED FORMULA)
# ============================================================
def evolve_ratings(ranked, cup_champ, soe_champ, sb_champ):
    final_ratings = {}
    final_deltas = {}
    
    for rank_idx, team in enumerate(ranked):
        actual_rank = rank_idx + 1
        base_rating = BASE_RATINGS[team].Overall
        expected_rank = EXPECTED_RANKS[team]
        
        adjustment = 0.0
        
        if actual_rank == 1: adjustment += 1.5
        elif actual_rank == 2: adjustment += 1.0
        elif actual_rank == 3: adjustment += 0.75
        elif actual_rank <= 10: adjustment += 0.25
        
        adjustment += (expected_rank - actual_rank) * 0.15
        
        phase_bonus = 0.0
        if team == cup_champ: phase_bonus += 0.75
        if team == soe_champ: phase_bonus += 0.75
        if team == sb_champ:  phase_bonus += 1.5
        
        if team in BOTTOM_8: phase_bonus *= 1.5
        adjustment += phase_bonus
        
        clamped_adj = clamp(adjustment, -4.0, 4.0)
        final_deltas[team] = clamped_adj
        
        new_overall = clamp(base_rating + clamped_adj, 40.0, 99.0)
        actual_shift = new_overall - base_rating
        
        final_ratings[team] = Ratings(
            OFF=clamp(BASE_RATINGS[team].OFF + actual_shift, 40, 99),
            DEF=clamp(BASE_RATINGS[team].DEF + actual_shift, 40, 99),
            SPT=clamp(BASE_RATINGS[team].SPT + actual_shift, 40, 99),
            Overall=new_overall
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
    st.subheader(f"Ratings (Start of Season {season})")
    df_ratings = pd.DataFrame([{"Team": k, "Overall": round(v.Overall, 1)} for k, v in current_ratings.items()])
    df_ratings = df_ratings.sort_values("Overall", ascending=False)
    st.dataframe(df_ratings, hide_index=True, use_container_width=True)

st.header(f"Season {season}")

if st.button("▶️ Simulate Season", type="primary"):
    with st.spinner("Simulating League, Cup, SOE, and Playoffs..."):
        run_seed = st.session_state.master_seed + season
        subs = SubStreams(run_seed)
        
        # 1. League
        sched_key = str(((season - 1) % 31) + 1)
        season_sched = master_schedule[sched_key]
        
        league_results = []
        for g in season_sched:
            res = sim_game(g["home"], g["away"], g["venue"], False, subs, "league", current_ratings)
            league_results.append(res)
            
        ranked, table = compute_league_table(league_results)
        
        # 2. Cup
        cup_final = sim_cup(subs, current_ratings)
        cup_champ = cup_final["winner"]
        
        # 3. SOE
        soe_final = sim_soe(subs, current_ratings)
        soe_champ = soe_final["winner"]
        
        # 4. Playoffs
        playoff_results = sim_playoffs(ranked, cup_champ, soe_champ, subs, current_ratings)
        sb_champ = playoff_results["Super Bowl"][0]["winner"]
        
        # 5. Evolve Ratings
        new_ratings, deltas = evolve_ratings(ranked, cup_champ, soe_champ, sb_champ)
        
        st.session_state.history.append({
            "Season": season,
            "League Champ": ranked[0],
            "Cup Champ": cup_champ,
            "SOE Champ": soe_champ,
            "SB Champ": sb_champ,
            "Deltas": deltas,
            "Ranked": ranked,
            "Table": table,
            "Cup Final": cup_final,
            "SOE Final": soe_final,
            "Playoffs": playoff_results
        })
        
        st.session_state.ratings = new_ratings
        st.session_state.season += 1
        st.rerun()

# Display Latest Season Results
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

# ---------------------------------------------------------
# HISTORICAL ARCHIVE
# ---------------------------------------------------------
if len(st.session_state.history) > 1:
    st.markdown("---")
    st.subheader("📚 Historical Archive")
    
    # Dropdown to select a past season
    available_seasons = [h["Season"] for h in st.session_state.history]
    selected_season = st.selectbox("Select Season to View", sorted(available_seasons, reverse=True))
    
    # Find the selected season data
    h = next(x for x in st.session_state.history if x["Season"] == selected_season)
    
    tab1, tab2, tab3 = st.tabs(["League Standings", "Cup & SOE Brackets", "Playoff Bracket"])
    
    with tab1:
        st.write(f"**Season {selected_season} Final League Standings**")
        df_hist = []
        for i, t in enumerate(h["Ranked"]):
            df_hist.append({"Rank": i+1, "Team": t, "Pts": h["Table"][t]["pts"], "GD": h["Table"][t]["gd"]})
        st.dataframe(pd.DataFrame(df_hist), hide_index=True, use_container_width=True)
        
    with tab2:
        col_a, col_b = st.columns(2)
        with col_a:
            st.write("**Cup Final**")
            cf = h["Cup Final"]
            st.write(f"{cf['home_team']} {cf['home_score']} - {cf['away_score']} {cf['away_team']}")
            st.success(f"Winner: {cf['winner']}")
        with col_b:
            st.write("**SOE Final**")
            sf = h["SOE Final"]
            st.write(f"{sf['home_team']} {sf['home_score']} - {sf['away_score']} {sf['away_team']}")
            st.success(f"Winner: {sf['winner']}")
            
    with tab3:
        st.write(f"**Season {selected_season} Playoff Results**")
        po = h["Playoffs"]
        
        st.write("**Seeds**")
        seeds_df = pd.DataFrame([{"Seed": k, "Team": v} for k, v in sorted(po["Seeds"].items())])
        st.dataframe(seeds_df, hide_index=True, use_container_width=True)
        
        for round_name in ["Wild Card", "Divisional", "Bracket Championship", "Super Bowl"]:
            st.write(f"**{round_name}**")
            games = po[round_name]
            df_g = pd.DataFrame([{
                "Away": g["away_team"], "Away Score": g["away_score"],
                "Home": g["home_team"], "Home Score": g["home_score"],
                "Winner": g["winner"]
            } for g in games])
            st.dataframe(df_g, hide_index=True, use_container_width=True)

# Rating History Matrix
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
