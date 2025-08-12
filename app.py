# -*- coding: utf-8 -*-
import streamlit as st
import pandas as pd

# =========================
# 기본 설정
# =========================
DEFAULT_START_BUDGET = 100
DEFAULT_MIN_BID = 1
DEFAULT_BID_STEP = 1
DEFAULT_SNAKE = True

DEFAULT_ROLES_TEXT = "Top, Jungle, Mid, ADC, Support"  # NEW: 기본 역할 문자열

ROLE_ALIASES = {
    "top": "Top", "탑": "Top",
    "jungle": "Jungle", "jg": "Jungle", "jgl": "Jungle", "정글": "Jungle",
    "mid": "Mid", "midlane": "Mid", "미드": "Mid",
    "adc": "ADC", "ad": "ADC", "bot": "ADC", "bottom": "ADC", "원딜": "ADC",
    "support": "Support", "sup": "Support", "supp": "Support", "서폿": "Support"
}
TIER_POINTS = {
    "Iron":1,"Bronze":2,"Silver":3,"Gold":4,"Platinum":5,
    "Emerald":6,"Diamond":7,"Master":8,"Grandmaster":9,"Challenger":10
}

# =========================
# 유틸/로직
# =========================
def build_roles_list(text_csv: str):  # NEW: 콤마 입력을 역할 리스트로
    roles = []
    for raw in [x.strip() for x in (text_csv or "").split(",") if x.strip()]:
        key = raw.lower().replace(" ","")
        mapped = ROLE_ALIASES.get(key, "ADC" if raw.upper()=="ADC" else raw.title())
        if mapped not in roles:
            roles.append(mapped)
    return roles or ["Top","Jungle","Mid","ADC","Support"]

def normalize_role(s: str) -> str:
    if not isinstance(s, str): return ""
    key = s.strip().lower().replace(" ","")
    if key in ROLE_ALIASES: return ROLE_ALIASES[key]
    if key == "adc": return "ADC"
    return s.strip().title()

def role_index(role: str):
    # NEW: 고정 ROLES 대신 세션의 동적 역할 사용
    roles = st.session_state.ROLES
    r = normalize_role(role)
    return roles.index(r) if r in roles else None

def assign_to_team(team: dict, player: dict) -> bool:
    """주포→부포→빈 슬롯 순으로 배치"""
    roles = st.session_state.ROLES  # NEW
    name = player["Name"]
    pri = normalize_role(player["Primary"])
    sec = normalize_role(player["Secondary"])
    ci = role_index(pri)
    if ci is not None and team["slots"][ci] is None:
        team["slots"][ci] = name; team["members"].append(player); return True
    ci = role_index(sec)
    if ci is not None and team["slots"][ci] is None:
        team["slots"][ci] = name; team["members"].append(player); return True
    for i in range(len(roles)):
        if team["slots"][i] is None:
            team["slots"][i] = name; team["members"].append(player); return True
    return False

def assign_to_team_specific(team: dict, player: dict, role_name: str) -> bool:
    """선택한 역할 슬롯에 강제 배치(해당 슬롯이 비어있을 때만)."""
    idx = role_index(role_name)
    if idx is None: return False
    if team["slots"][idx] is not None: return False
    team["slots"][idx] = player["Name"]
    team["members"].append(player)
    return True

def team_power(team: dict) -> float:
    roles = st.session_state.ROLES  # NEW
    power = 0.0
    for i, nm in enumerate(team["slots"]):
        if nm is None: continue
        m = next((x for x in team["members"] if x["Name"] == nm), None)
        if not m: continue
        slot_role = roles[i]
        if normalize_role(m["Primary"]) == slot_role: w = st.session_state.W_PRIMARY
        elif normalize_role(m["Secondary"]) == slot_role: w = st.session_state.W_SECONDARY
        else: w = st.session_state.W_OFFROLE
        power += float(m.get("TierPts", 0)) * w
    return round(power, 2)

def team_need(team: dict) -> int:
    return team["slots"].count(None)

def eligible_team_indices():
    teams = st.session_state.teams
    return [i for i,t in enumerate(teams)
            if team_need(t) > 0 and t["budget"] >= st.session_state.MIN_BID]

def init_state_from_df(df: pd.DataFrame):
    """CSV로 상태 초기화 (팀 수/역할 반영 + 캡틴 자동 보충/제한)"""
    df = df.copy()
    df["TierPts"] = df["Tier"].map(TIER_POINTS).fillna(0)
    df["Primary"] = df["Primary"].map(normalize_role)
    df["Secondary"] = df["Secondary"].map(normalize_role)

    team_count = st.session_state.TEAM_COUNT            # NEW
    roles = st.session_state.ROLES                      # NEW

    # 캡틴/비캡틴 분리
    caps_df = df[df["IsCaptain"].astype(str).str.upper().eq("TRUE")].copy()
    others_df = df[~df["IsCaptain"].astype(str).str.upper().eq("TRUE")].copy()

    # 캡틴 과다 → 상위 티어 team_count명만 채택 / 캡틴 부족 → others에서 티어 높은 순으로 보충
    caps_df = caps_df.sort_values("TierPts", ascending=False)
    if len(caps_df) >= team_count:
        picked_caps = caps_df.head(team_count).to_dict("records")
        remaining_df = pd.concat([others_df, caps_df.iloc[team_count:]], ignore_index=True)
    else:
        need = team_count - len(caps_df)
        fill = others_df.sort_values("TierPts", ascending=False).head(need)
        picked_caps = pd.concat([caps_df, fill], ignore_index=True).to_dict("records")
        # 보충에 쓴 선수는 others에서 제외
        remaining_df = others_df[~others_df["Name"].isin(fill["Name"])]

    others = remaining_df.to_dict("records")
    if len(picked_caps) < 2:
        st.error(f"캡틴(보충 포함) 수가 {len(picked_caps)}명입니다. 최소 2명 이상 필요.")
        st.stop()

    # 팀 생성: 정확히 team_count개
    teams = []
    for i in range(team_count):
        c = picked_caps[i]
        t = {"captain": c, "members":[c], "slots":[None]*len(roles), "budget": st.session_state.START_BUDGET}
        assign_to_team(t, c)
        teams.append(t)

    st.session_state.teams = teams
    st.session_state.remaining = others
    st.session_state.nom_idx = 0
    st.session_state.direction = 1
    st.session_state.high_team = None
    st.session_state.high_bid = 0
    st.session_state.nominee = None
    st.session_state.started = True

    # 라운드 상태
    st.session_state.passed_round = set()

    # 각 팀의 “배치 역할 선택” 초기값
    st.session_state.assign_role = {i: "AUTO" for i in range(len(teams))}

def pick_auto(nom_team, pool):
    if not pool: return None
    roles = st.session_state.ROLES  # NEW
    need_roles = [roles[i] for i,v in enumerate(nom_team["slots"]) if v is None]
    def score(p):
        s = p["TierPts"]*10
        if p["Primary"] in need_roles: s += 3
        if p["Secondary"] in need_roles: s += 1
        return (-s, p["Name"])
    return sorted(pool, key=score)[0]

def next_nomination():
    teams = st.session_state.teams
    pool = st.session_state.remaining
    n = len(teams)
    if team_need(teams[st.session_state.nom_idx]) == 0:
        if st.session_state.SNAKE:
            if (st.session_state.direction==1 and st.session_state.nom_idx==n-1) or (st.session_state.direction==-1 and st.session_state.nom_idx==0):
                st.session_state.direction *= -1
            st.session_state.nom_idx += st.session_state.direction
        else:
            st.session_state.nom_idx = (st.session_state.nom_idx + 1) % n
        return next_nomination()
    st.session_state.nominee = pick_auto(teams[st.session_state.nom_idx], pool)
    st.session_state.high_team = None
    st.session_state.high_bid = 0
    st.session_state.passed_round = set()

def award_current():
    hi = st.session_state.high_team
    nm = st.session_state.nominee
    if hi is None or nm is None: return
    bid = st.session_state.high_bid
    t = st.session_state.teams[hi]
    if bid > t["budget"]: return

    # 선택된 배치 역할 우선 시도
    desired = st.session_state.assign_role.get(hi, "AUTO")
    if desired != "AUTO":
        ok = assign_to_team_specific(t, nm, desired)
        if not ok:
            st.warning(f"Team{hi+1}: 선택한 역할({desired}) 슬롯이 비었는지 확인하세요. (자동 배치로 시도하지 않음)")
            return
    else:
        ok = assign_to_team(t, nm)
        if not ok:
            st.warning("배치 실패: 팀 슬롯이 꽉 찼습니다.")
            return

    # 예산 차감 & 풀에서 제거
    t["budget"] -= bid
    pool = st.session_state.remaining
    st.session_state.remaining = [p for p in pool if str(p["ID"]) != str(nm["ID"])]

    # 다음 지명자로 이동
    n = len(st.session_state.teams)
    if st.session_state.SNAKE:
        if (st.session_state.direction==1 and st.session_state.nom_idx==n-1) or (st.session_state.direction==-1 and st.session_state.nom_idx==0):
            st.session_state.direction *= -1
        st.session_state.nom_idx += st.session_state.direction
    else:
        st.session_state.nom_idx = (st.session_state.nom_idx + 1) % n

    # 라운드 리셋
    st.session_state.nominee = None
    st.session_state.high_team = None
    st.session_state.high_bid = 0
    st.session_state.passed_round = set()

    next_nomination()

def cancel_nomination():
    n = len(st.session_state.teams)
    if st.session_state.SNAKE:
        if (st.session_state.direction==1 and st.session_state.nom_idx==n-1) or (st.session_state.direction==-1 and st.session_state.nom_idx==0):
            st.session_state.direction *= -1
        st.session_state.nom_idx += st.session_state.direction
    else:
        st.session_state.nom_idx = (st.session_state.nom_idx + 1) % n
    st.session_state.nominee = None
    st.session_state.high_team = None
    st.session_state.high_bid = 0
    st.session_state.passed_round = set()
    next_nomination()

def all_others_passed():
    elig = set(eligible_team_indices())
    if st.session_state.high_team is None:
        return False
    others = elig - {st.session_state.high_team}
    return others.issubset(st.session_state.passed_round)

def everyone_passed_no_bid():
    elig = set(eligible_team_indices())
    return (st.session_state.high_team is None) and (elig == st.session_state.passed_round) and len(elig) > 0

# NEW: 수동 포지션 재배치(빈 슬롯으로 이동)
def move_member_to_role(team: dict, player_name: str, dest_role: str) -> bool:
    roles = st.session_state.ROLES
    dest_idx = role_index(dest_role)
    if dest_idx is None: return False
    if team["slots"][dest_idx] is not None: return False  # 빈 슬롯만 허용(충돌 최소화)
    # 현재 위치 찾기
    cur_idx = None
    for i, nm in enumerate(team["slots"]):
        if nm == player_name:
            cur_idx = i; break
    if cur_idx is None: return False
    # 이동
    team["slots"][cur_idx] = None
    team["slots"][dest_idx] = player_name
    return True

# =========================
# UI
# =========================
st.set_page_config(page_title="LoL Auction Draft", layout="wide")

# 상단: 제목 + 사용법 버튼
top_col1, top_col2 = st.columns([3,1])
with top_col1:
    st.title("LoL 실시간 경매 드래프트")
with top_col2:
    if st.button("사용법", use_container_width=True):
        st.session_state["show_help"] = not st.session_state.get("show_help", True)

if st.session_state.get("show_help", True):
    with st.expander("📖 프로그램 사용법", expanded=True):
        st.markdown("""
**개요**  
- CSV에서 참가자 로드 → 팀 수/역할을 선택 후 **드래프트 시작/리셋**으로 초기화  
- 각 지명 차례마다 추천 후보 자동 제안, 팀은 **입찰/패스**로 참여  
- 모두 패스면 지명 취소, 한 팀만 남으면 **자동 낙찰**  
- **낙찰 시 배치 역할 선택**(AUTO 또는 특정 역할)  
- **팀 카드 하단의 ‘포지션 변경’**으로 배정 후에도 빈 슬롯으로 수동 이동 가능

**버튼 설명**  
- **입찰**: 팀별 최소 금액 이상 입력 후 클릭  
- **패스**: 이번 선수에 대해 건너뜀 (라운드 내 재입찰 가능)  
- **낙찰**: 현재 최고 입찰 팀으로 즉시 낙찰(선택한 배치 역할로 배치)  
- **지명 취소(모두 패스)**: 입찰자 없이 전원 패스일 때  
- **드래프트 시작/리셋**: CSV + 팀 수/역할 설정 반영하여 초기화
""")

# 사이드바: 설정 & 데이터 로드
with st.sidebar:
    st.header("설정")
    # NEW: 팀 수/역할 목록(콤마)
    st.session_state.TEAM_COUNT = st.number_input("팀 수", 2, 20, st.session_state.get("TEAM_COUNT", 6), 1)
    roles_text = st.text_input("역할 목록(콤마로 구분)", st.session_state.get("ROLES_TEXT", DEFAULT_ROLES_TEXT))
    st.session_state.ROLES_TEXT = roles_text
    st.session_state.ROLES = build_roles_list(roles_text)

    st.session_state.START_BUDGET = st.number_input("시작 예산", 10, 9999, st.session_state.get("START_BUDGET", DEFAULT_START_BUDGET), 1)
    st.session_state.MIN_BID     = st.number_input("최소 입찰", 1, 99, st.session_state.get("MIN_BID", DEFAULT_MIN_BID), 1)
    st.session_state.BID_STEP    = st.number_input("증액 단위", 1, 99, st.session_state.get("BID_STEP", DEFAULT_BID_STEP), 1)
    st.session_state.SNAKE       = st.toggle("스네이크 지명", value=st.session_state.get("SNAKE", DEFAULT_SNAKE))
    st.session_state.W_PRIMARY   = st.slider("주포 가중치", 0.0, 2.0, st.session_state.get("W_PRIMARY", 1.0), 0.05)
    st.session_state.W_SECONDARY = st.slider("부포 가중치", 0.0, 2.0, st.session_state.get("W_SECONDARY", 0.6), 0.05)
    st.session_state.W_OFFROLE   = st.slider("오프롤 가중치", 0.0, 2.0, st.session_state.get("W_OFFROLE", 0.25), 0.05)

    st.divider()
    uploaded = st.file_uploader("players.csv 업로드", type=["csv"])
    if uploaded:
        df = pd.read_csv(uploaded, dtype=str).fillna("")
    else:
        try:
            df = pd.read_csv("players.csv", dtype=str).fillna("")
        except:
            df = pd.DataFrame()

    if not df.empty:
        st.caption("미리보기")
        st.dataframe(df, use_container_width=True, height=200)

    if st.button("드래프트 시작/리셋", use_container_width=True, type="primary", disabled=df.empty):
        init_state_from_df(df)
        next_nomination()

# 초기 가드
if not st.session_state.get("started"):
    st.info("사이드바에서 팀 수/역할을 설정하고 players.csv 로드 후 **드래프트 시작/리셋**을 누르세요.")
    st.markdown("---")
    st.caption("Copyright 2025 김원섭 (@couldblamemeforeveryth)\n\n- 제작자 1차 배포 외 무단 배포 금지")
    st.stop()

teams = st.session_state.teams
remaining = st.session_state.remaining
ROLES = st.session_state.ROLES  # (아래 표시에 사용)

# 상단 지표
metr = st.columns(4)
with metr[0]:
    st.metric("팀 수", len(teams))
with metr[1]:
    need_total = sum(team_need(t) for t in teams)
    st.metric("남은 전체 슬롯", need_total)
with metr[2]:
    st.metric("남은 선수", len(remaining))
with metr[3]:
    ht = st.session_state.high_team
    hb = st.session_state.high_bid
    st.metric("현재 최고입찰", f"Team{(ht+1) if ht is not None else '-'} / {hb}")

# 현재 지명자/후보
nominator = st.session_state.nom_idx + 1
st.subheader(f"현재 지명: Team{nominator}")
nominee = st.session_state.nominee
if nominee:
    st.success(f"지명 후보: [{nominee['ID']}] {nominee['Name']} | {nominee['Tier']} | {nominee['Primary']}/{nominee['Secondary']}")
else:
    st.warning("지명 후보가 없습니다. (모든 팀 완성 or 풀 소진)")

# 팀 보드 + 입찰/패스 + 배치 역할 선택 + (NEW) 수동 포지션 변경
st.divider()
st.subheader("팀 현황 / 입찰")
grid_cols = st.columns(len(teams))
for i, c in enumerate(grid_cols):
    with c:
        t = teams[i]
        st.markdown(f"**Team{i+1}**")
        st.write(f"Budget: {t['budget']} | Need: {team_need(t)} | Power: {team_power(t)}")
        slot_df = pd.DataFrame({"Role": ROLES, "Player": [s if s else "-" for s in t["slots"]]})
        st.table(slot_df)

        # (NEW) 수동 포지션 변경 UI: 멤버→빈 슬롯
        with st.expander("포지션 변경(빈 슬롯으로 이동)", expanded=False):
            # 팀 내 멤버 이름 목록
            members = [m["Name"] for m in t["members"] if m]  # None 캡틴 안전
            move_player = st.selectbox("멤버 선택", ["선택"] + members, key=f"move_player_{i}")
            # 빈 슬롯만 선택지로
            empty_roles = [ROLES[idx] for idx, v in enumerate(t["slots"]) if v is None]
            dest_role = st.selectbox("이동할 역할(빈 슬롯)", ["선택"] + empty_roles, key=f"dest_role_{i}")
            if st.button("포지션 변경", key=f"btn_move_{i}",
                         disabled=(move_player=="선택" or dest_role=="선택")):
                ok = move_member_to_role(t, move_player, dest_role)
                if ok: st.success(f"{move_player} → {dest_role} 이동 완료")
                else:  st.warning("이동 실패(대상 슬롯이 비어있는지, 멤버가 팀에 있는지 확인).")

        # 배치 역할 선택 (AUTO 또는 특정 역할)
        assign_options = ["AUTO"] + ROLES
        selected = st.selectbox("배치 역할 선택", assign_options,
                                index=assign_options.index(st.session_state.assign_role.get(i, "AUTO")),
                                key=f"assignrole_{i}")
        st.session_state.assign_role[i] = selected

        # 입찰/패스 UI
        disabled_team = (nominee is None or team_need(t)==0 or t["budget"]<st.session_state.MIN_BID)
        min_allowed = (st.session_state.MIN_BID if st.session_state.high_team is None
                       else max(st.session_state.MIN_BID, st.session_state.high_bid + st.session_state.BID_STEP))
        bid = st.number_input(f"입찰가(최소 {min_allowed})", min_value=0, step=1, key=f"bid_{i}")
        colb1, colb2 = st.columns(2)
        with colb1:
            btn_bid = st.button("입찰", key=f"bidbtn_{i}",
                                disabled=disabled_team or (i in st.session_state.passed_round))
        with colb2:
            btn_pass = st.button("패스", key=f"passbtn_{i}",
                                 disabled=(nominee is None or i in st.session_state.passed_round or team_need(t)==0))

        if btn_bid:
            if bid < min_allowed:
                st.warning(f"Team{i+1}: 최소 {min_allowed} 이상 입력하세요.")
            elif bid > t["budget"]:
                st.warning(f"Team{i+1}: 예산 초과입니다.")
            else:
                st.session_state.high_team = i
                st.session_state.high_bid = bid
                if i in st.session_state.passed_round:
                    st.session_state.passed_round.remove(i)
                st.toast(f"Team{i+1} 입찰 {bid} (배치: {st.session_state.assign_role.get(i,'AUTO')})", icon="✅")

        if btn_pass:
            st.session_state.passed_round.add(i)
            st.toast(f"Team{i+1} 패스", icon="❎")

# 라운드 자동 판정
if nominee and st.session_state.high_team is not None and all_others_passed():
    st.success(f"모두 패스: {nominee['Name']} → Team{st.session_state.high_team+1} 에 자동 낙찰({st.session_state.high_bid})")
    award_current()
elif nominee and everyone_passed_no_bid():
    st.info("모두 패스(입찰 없음) → 지명 취소 후 다음 지명자로 이동합니다.")
    cancel_nomination()

# 하단 컨트롤
st.divider()
colA, colB, colC, colD = st.columns([1,1,1,3])
with colA:
    if st.button("낙찰", type="primary",
                 disabled=st.session_state.high_team is None or nominee is None):
        award_current()
with colB:
    if st.button("지명 취소(모두 패스)"):
        cancel_nomination()
with colC:
    if st.button("다음 지명(자동 추천)", disabled=len(remaining)==0):
        next_nomination()
with colD:
    elig = eligible_team_indices()
    if st.session_state.passed_round:
        passed_list = [f"Team{i+1}" for i in sorted(st.session_state.passed_round)]
        st.caption("이번 라운드 패스 팀: " + ", ".join(passed_list))
    else:
        st.caption("이번 라운드 패스 팀: 없음")

# 남은 선수
st.divider()
st.subheader("남은 선수")
if remaining:
    view_df = pd.DataFrame(remaining)[["ID","Name","Tier","Primary","Secondary"]]
    st.dataframe(view_df, use_container_width=True, height=240)
else:
    st.write("남은 선수가 없습니다.")

# 종료 안내
if all(team_need(t)==0 for t in teams):
    st.success("✅ 모든 팀 완성! 상단 지표/팀 보드에서 최종 결과를 확인하세요.")

# 하단 저작권
st.markdown("---")
st.caption("Copyright 2025 김원섭 (@couldblamemeforeveryth)\n\n- 제작자 1차 배포 외 무단 배포 금지")
