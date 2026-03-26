import copy
from dataclasses import dataclass
from typing import Dict, List, Tuple

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

st.set_page_config(page_title="Panama Canal EBS Premium Demo", layout="wide")

# --------------------------------------------------
# Brand / theme
# --------------------------------------------------
BRAND = {
    "navy": "#0D274D",
    "canal_blue": "#1177B6",
    "teal": "#0FA3B1",
    "gold": "#D8A73D",
    "sand": "#F4EFE6",
    "ink": "#10243E",
    "slate": "#6B7A90",
    "success": "#1E8E5A",
    "warn": "#D97706",
    "danger": "#C0392B",
    "card": "#FFFFFF",
    "bg": "#F6F9FC",
}

PRESENTER_FLOW = [
    "Executive Overview",
    "Rule Engine Console",
    "Standard Booking Use Case",
    "Special Competition",
    "Auction Simulator",
    "Slot History",
    "Audit Trail",
]

PRESENTER_NOTES = {
    "Executive Overview": "Open with the business story: this is an operations twin for Panama Canal booking orchestration, not just a dashboard. Emphasize inventory transparency, rule-driven allocation, premium slot monetization, and auditability.",
    "Rule Engine Console": "Show that decisions are explainable. Walk through how the engine derives the window, applies N-07 style constraints, evaluates category limits, and then chooses FCFS, competition, or auction.",
    "Standard Booking Use Case": "Position this as the most common operational path: a booking change with full validation, downstream updates, and intelligent post-release handling of the previous slot.",
    "Special Competition": "Use this to demonstrate fairness and governance when a released slot appears and multiple eligible customers compete for it.",
    "Auction Simulator": "Highlight revenue optimization, parameterized reserve logic, and operational controls within the 7-to-2-day release window.",
    "Slot History": "Show end-to-end traceability: who owned the slot, what happened to price, when penalties or service fees were triggered, and how the asset changed hands.",
    "Audit Trail": "End on trust: every action is attributable to planner, coordinator, system, and downstream systems such as billing, VUMPA, and EVTMS.",
}

# --------------------------------------------------
# Demo data aligned to uploaded scenario docs
# --------------------------------------------------
SLOT_CONFIG = {
    "Neopanamax": {
        "Special Period": 1,
        "Period 1 (90 Days)": 0,
        "LoTSA ≤50 Days": 3,
        "Period 1A (30–15 Days)": 3,
        "Period 2 (14–8 Days)": 2,
        "Auctions": 1,
        "Total": 10,
    },
    "Supers": {
        "Special Period": 3,
        "Period 1 (90 Days)": 6,
        "LoTSA ≤50 Days": 0,
        "Period 1A (30–15 Days)": 0,
        "Period 2 (14–8 Days)": 10,
        "Auctions": 1,
        "Total": 20,
    },
    "Regular": {
        "Special Period": 2,
        "Period 1 (90 Days)": 1,
        "LoTSA ≤50 Days": 0,
        "Period 1A (30–15 Days)": 0,
        "Period 2 (14–8 Days)": 2,
        "Auctions": 1,
        "Total": 6,
    },
}

BASE_PRICES = {
    "Neopanamax": {"standard": 100000, "auction": 100000, "high_demand": 110000},
    "Supers": {"standard": 50000, "auction": 55000, "high_demand": 55000},
    "Regular": {"standard": 12000, "auction": 15000, "high_demand": 15000},
}

RULE_DESCRIPTIONS = {
    0: "Hard operational admissibility and safety limits — dimensions, draft, daylight constraints, directional windows, LNG/conditioned restrictions, HML gatekeeping.",
    1: "Base slot inventory by vessel category and booking period — the starting allocation frame for Neopanamax, Supers, and Regular vessels.",
    2: "Eligibility by booking window — Special Period, Period 1, LoTSA, Period 1A, Period 2, Auction, or out-of-window rejection.",
    3: "Priority sequencing within a contested period — segment ranking, configured preference order, and decision traceability.",
    4: "Customer code controls and product-specific limits — customer daily caps, non-eligibility conditions, and anti-concentration checks.",
    5: "Restriction counting logic — restricted vessels, conditioned slots, dual-impact restrictions, and counter saturation checks.",
    6: "Dynamic reallocation and carryover — how released or unused slots move into FCFS, competition, or auction pools.",
    7: "Market mechanism selection — whether demand is fulfilled directly, routed to special competition, or monetized through auction.",
}

RULE_DETAIL_LIBRARY = {
    0: [
        "Validate LOA / beam / draft admissibility before any inventory check.",
        "Apply HML restrictions to swaps, substitutions, or date changes where configured.",
        "Respect directional and daylight limitations before confirming a slot.",
        "Track LNG and other conditioned vessels against daily operational caps.",
    ],
    1: [
        "Read period-specific capacity for each vessel category.",
        "Compare live occupied count against configured total.",
        "Surface remaining direct inventory before invoking dynamic release paths.",
    ],
    2: [
        "Derive booking window using transit lead time and LoTSA flags.",
        "Block unsupported period-category combinations.",
        "Route 7-to-2-day requests into auction-enabled flow where configured.",
    ],
    3: [
        "Rank vessel segments using configurable period priorities.",
        "Use ranking to support recommendation in oversubscribed windows.",
        "Retain coordinator override while preserving auditability.",
    ],
    4: [
        "Check customer daily slot holdings against configurable caps.",
        "Apply product-specific participation restrictions.",
        "Prevent concentration before final confirmation.",
    ],
    5: [
        "Count restricted vessels against daily quotas.",
        "Apply conditioned slot qualifiers such as HML=C only.",
        "Escalate when a vessel consumes multiple restriction counters.",
    ],
    6: [
        "On cancellation or change-date release, determine whether inventory carries over or is republished.",
        "Select the right republishing path based on period, demand, and parameterization.",
        "Log every transition in the slot event ledger.",
    ],
    7: [
        "Choose direct confirmation when inventory is open and uncontested.",
        "Choose special competition when released inventory is contested in the configured release cycle.",
        "Choose auction in the premium late-booking window or when monetization rules apply.",
    ],
}

PERIOD_PRIORITY = {
    "Period 1A (30–15 Days)": ["Full Container", "LNG", "LPG", "Vehicle Carrier/RoRo"],
    "Period 2 (14–8 Days)": ["Full Container", "LNG", "Vehicle Carrier/RoRo", "LPG"],
    "default": ["Full Container", "LNG", "LPG", "Vehicle Carrier/RoRo"],
}

DEFAULT_DAY_STATE = {
    "date": "2026-03-15",
    "direction": "North–South",
    "occupied": {"Neopanamax": 8, "Supers": 15, "Regular": 4},
    "restricted": {
        "neopanamax_daylight_per_direction": 1,
        "supers_daylight_combined": 5,
        "regular_restricted_total": 1,
        "lng_total": 1,
    },
    "released_slots": [],
}

STANDARD_REQUEST = {
    "customer": "MARINE GLOBAL LINES",
    "vessel": "MV PACIFIC STAR",
    "category": "Regular",
    "segment": "Vehicle Carrier/RoRo",
    "direction": "Southbound to Northbound",
    "hml": "C",
    "days_before_transit": 12,
    "requested_action": "Change Date",
    "current_date": "2026-02-20",
    "new_date": "2026-02-22",
    "lotsa": False,
    "loa_ok": True,
    "beam_ok": True,
    "draft_ok": True,
    "lng": False,
    "same_customer_daily_slots": 1,
}

COMPETITION_APPLICANTS = [
    {"customer": "Atlantic Blue", "ranking": 92, "segment": "Full Container", "hml": "C", "valid": True, "eta_variance_hr": 3, "prior_bookings": 1, "requested_direction": "North–South"},
    {"customer": "Pacific East", "ranking": 86, "segment": "LNG", "hml": "C", "valid": True, "eta_variance_hr": 5, "prior_bookings": 0, "requested_direction": "North–South"},
    {"customer": "Canal Bridge", "ranking": 81, "segment": "Vehicle Carrier/RoRo", "hml": "D", "valid": True, "eta_variance_hr": 7, "prior_bookings": 1, "requested_direction": "North–South"},
    {"customer": "Harbor Meridian", "ranking": 76, "segment": "LPG", "hml": "C", "valid": True, "eta_variance_hr": 4, "prior_bookings": 2, "requested_direction": "North–South"},
]

AUCTION_BIDS = [
    {"customer": "Global Maritime", "bid": 250000, "valid": True, "payment_profile": "Gold", "bid_time": "14:04"},
    {"customer": "BlueWave Carriers", "bid": 180000, "valid": True, "payment_profile": "Silver", "bid_time": "14:12"},
    {"customer": "OceanLink Group", "bid": 160000, "valid": True, "payment_profile": "Gold", "bid_time": "14:19"},
    {"customer": "Straits Cargo", "bid": 145000, "valid": True, "payment_profile": "Bronze", "bid_time": "14:28"},
]

PRICE_HISTORY = [
    {"event_order": 1, "event": "Initial allocation", "customer": "OceanLine Corp.", "stage": "Period 1A", "price": 100000, "detail": "Standard Neopanamax fee", "owner_status": "Confirmed"},
    {"event_order": 2, "event": "Substitution", "customer": "OceanLine Corp.", "stage": "6 days", "price": 160000, "detail": "60% tariff applied on booking fee", "owner_status": "Retained"},
    {"event_order": 3, "event": "Cancellation", "customer": "Customer B", "stage": "5 days", "price": 80000, "detail": "80% cancellation fee", "owner_status": "Released"},
    {"event_order": 4, "event": "Auction win", "customer": "Global Maritime", "stage": "High demand", "price": 250000, "detail": "Winning auction bid", "owner_status": "Transferred"},
    {"event_order": 5, "event": "Swap", "customer": "Global Maritime", "stage": "4 days", "price": 252500, "detail": "1% swap fee", "owner_status": "Retained"},
    {"event_order": 6, "event": "Final auction win", "customer": "BlueWave Carriers", "stage": "Re-auction", "price": 180000, "detail": "Reallocated released slot", "owner_status": "Transferred"},
]

VESSEL_PIPELINE = [
    {"vessel": "MV PACIFIC STAR", "customer": "Marine Global", "category": "Regular", "segment": "Vehicle Carrier/RoRo", "window": "Period 2", "status": "Change Date Pending", "requested_fee": 12000},
    {"vessel": "MV ATLANTIC CROWN", "customer": "Atlantic Blue", "category": "Neopanamax", "segment": "Full Container", "window": "LoTSA", "status": "Competition Eligible", "requested_fee": 100000},
    {"vessel": "LNG ORION", "customer": "Pacific East", "category": "Neopanamax", "segment": "LNG", "window": "LoTSA", "status": "Competition Eligible", "requested_fee": 100000},
    {"vessel": "MV STRAITS APEX", "customer": "Global Maritime", "category": "Neopanamax", "segment": "Full Container", "window": "Auction", "status": "Premium Bid Submitted", "requested_fee": 250000},
    {"vessel": "MV ISLAND FORWARD", "customer": "BlueWave Carriers", "category": "Supers", "segment": "LPG", "window": "Period 1", "status": "Confirmed", "requested_fee": 50000},
    {"vessel": "MV ANDES HORIZON", "customer": "Harbor Meridian", "category": "Regular", "segment": "LPG", "window": "Period 2", "status": "Waitlisted", "requested_fee": 12000},
]

SLOT_EVENT_LEDGER = [
    {"timestamp": "07:00", "slot_id": "NP-2026-03-15-01", "event": "Released via cancellation", "channel": "Dynamic Slot Manager", "status": "Open"},
    {"timestamp": "07:14", "slot_id": "NP-2026-03-15-01", "event": "Competition generated", "channel": "Coordinator", "status": "Published"},
    {"timestamp": "09:20", "slot_id": "NP-2026-03-15-01", "event": "Competition awarded", "channel": "Rules + Coordinator", "status": "Reserved"},
    {"timestamp": "12:10", "slot_id": "NP-2026-03-15-02", "event": "Late inventory released", "channel": "Dynamic Slot Manager", "status": "Auction Eligible"},
    {"timestamp": "14:30", "slot_id": "NP-2026-03-15-02", "event": "Auction closed", "channel": "Auction Engine", "status": "Reserved"},
]

INTEGRATION_EVENTS = [
    {"system": "Billing", "event": "Booking fee generated", "mode": "Sync", "status": "Ready"},
    {"system": "VUMPA", "event": "Visit registration aligned", "mode": "Sync", "status": "Ready"},
    {"system": "EVTMS", "event": "Schedule update pushed", "mode": "Sync", "status": "Ready"},
    {"system": "Planner Workbench", "event": "Parameter review task", "mode": "Human-in-loop", "status": "Ready"},
]


@dataclass
class RuleResult:
    rule_no: int
    title: str
    status: str
    message: str


def inject_css() -> None:
    st.markdown(
        f"""
        <style>
        .stApp {{
            background: linear-gradient(180deg, {BRAND['bg']} 0%, #ffffff 35%, {BRAND['bg']} 100%);
            color: {BRAND['ink']};
        }}
        .hero-wrap {{
            background: linear-gradient(135deg, {BRAND['navy']} 0%, {BRAND['canal_blue']} 55%, {BRAND['teal']} 100%);
            padding: 22px 26px;
            border-radius: 22px;
            color: white;
            box-shadow: 0 14px 40px rgba(13,39,77,0.18);
            margin-bottom: 18px;
        }}
        .hero-title {{ font-size: 2rem; font-weight: 800; margin-bottom: 6px; }}
        .hero-sub {{ font-size: 1rem; opacity: 0.92; }}
        .chip-row {{ display:flex; gap:10px; flex-wrap:wrap; margin-top:14px; }}
        .chip {{ background: rgba(255,255,255,0.16); border: 1px solid rgba(255,255,255,0.18); padding: 8px 12px; border-radius: 999px; font-size: 0.88rem; }}
        .section-card {{
            background: {BRAND['card']};
            border: 1px solid #E6ECF4;
            border-radius: 18px;
            padding: 16px 18px;
            box-shadow: 0 8px 26px rgba(16,36,62,0.05);
        }}
        .metric-card {{
            background: white;
            border: 1px solid #E8EEF6;
            border-radius: 18px;
            padding: 14px 16px;
            box-shadow: 0 10px 24px rgba(16,36,62,0.05);
        }}
        .metric-label {{ color: {BRAND['slate']}; font-size: 0.86rem; margin-bottom: 6px; }}
        .metric-value {{ color: {BRAND['ink']}; font-size: 1.6rem; font-weight: 800; }}
        .metric-delta {{ color: {BRAND['teal']}; font-size: 0.86rem; margin-top: 4px; }}
        .status-pass {{ color: {BRAND['success']}; font-weight: 700; }}
        .status-warn {{ color: {BRAND['warn']}; font-weight: 700; }}
        .status-fail {{ color: {BRAND['danger']}; font-weight: 700; }}
        .presenter-note {{
            background: linear-gradient(180deg, #FFF8E9 0%, #FFFDF8 100%);
            border: 1px solid #F3E0A6;
            border-radius: 16px;
            padding: 14px 16px;
            color: {BRAND['ink']};
        }}
        .story-band {{
            background: #F8FBFE;
            border: 1px solid #E7EFF7;
            border-radius: 18px;
            padding: 12px 14px;
            margin-bottom: 12px;
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def init_state() -> None:
    defaults = {
        "day_state": copy.deepcopy(DEFAULT_DAY_STATE),
        "audit_log": [],
        "competition_run": False,
        "auction_run": False,
        "standard_run": False,
        "selected_scenario": "Executive Overview",
        "presenter_mode": True,
        "story_step": 0,
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def append_audit(actor: str, action: str, outcome: str) -> None:
    st.session_state.audit_log.insert(0, {"Actor": actor, "Action": action, "Outcome": outcome})


def determine_period(days_before: int, lotsa: bool) -> str:
    if 366 <= days_before <= 730:
        return "Special Period"
    if days_before >= 90:
        return "Period 1 (90 Days)"
    if lotsa and days_before <= 50:
        return "LoTSA ≤50 Days"
    if 15 <= days_before <= 30:
        return "Period 1A (30–15 Days)"
    if 8 <= days_before <= 14:
        return "Period 2 (14–8 Days)"
    if 2 <= days_before <= 7:
        return "Auction"
    return "Out of window"


def evaluate_rules(request: Dict, day_state: Dict) -> List[RuleResult]:
    results: List[RuleResult] = []
    category = request["category"]
    period = determine_period(request["days_before_transit"], request.get("lotsa", False))
    total_capacity = SLOT_CONFIG[category]["Total"]
    occupied = day_state["occupied"][category]
    available = max(total_capacity - occupied, 0)

    hard_failures = []
    if not request.get("loa_ok", True):
        hard_failures.append("LOA exceeds allowed limit")
    if not request.get("beam_ok", True):
        hard_failures.append("beam exceeds allowed limit")
    if not request.get("draft_ok", True):
        hard_failures.append("draft exceeds allowed limit")
    if category == "Neopanamax" and request["hml"] == "M":
        hard_failures.append("HML=M blocks substitutions/date-change participation")
    if category == "Neopanamax" and request.get("lng", False) and day_state["restricted"]["lng_total"] >= 2:
        hard_failures.append("daily LNG limit reached")
    results.append(RuleResult(0, "Hard constraints", "Fail" if hard_failures else "Pass", "; ".join(hard_failures) if hard_failures else "All hard operational constraints satisfied."))

    results.append(RuleResult(1, "Base slot allocation", "Pass" if available > 0 else "Warn", f"{category}: {available} slot(s) available out of {total_capacity}."))

    period_ok = period != "Out of window"
    if category in ["Supers", "Regular"] and period in ["LoTSA ≤50 Days", "Period 1A (30–15 Days)"]:
        period_ok = False
    results.append(RuleResult(2, "Booking window eligibility", "Pass" if period_ok else "Fail", f"Derived booking window: {period}."))

    priority_list = PERIOD_PRIORITY.get(period, PERIOD_PRIORITY["default"])
    priority_rank = priority_list.index(request["segment"]) + 1 if request["segment"] in priority_list else len(priority_list) + 1
    results.append(RuleResult(3, "Priority sequencing", "Pass", f"Segment {request['segment']} priority rank in {period}: {priority_rank}."))

    customer_limit_fail = category == "Supers" and request.get("same_customer_daily_slots", 0) >= 2 and period != "Auction"
    results.append(RuleResult(4, "Customer code limits", "Fail" if customer_limit_fail else "Pass", "Customer daily slot cap reached." if customer_limit_fail else f"Customer daily holdings remain within threshold ({request.get('same_customer_daily_slots', 0)} slot(s))."))

    restriction_notes = []
    restriction_fail = False
    if category == "Neopanamax" and period == "Period 2 (14–8 Days)" and request["hml"] != "C":
        restriction_fail = True
        restriction_notes.append("Conditioned Period 2 Neopanamax slot is valid only for HML=C")
    if category == "Regular" and request["hml"] in ["D", "M"] and day_state["restricted"]["regular_restricted_total"] >= 2:
        restriction_fail = True
        restriction_notes.append("Restricted regular vessel daily cap reached")
    if category == "Neopanamax" and request.get("lng", False) and request["hml"] in ["D", "M"]:
        restriction_notes.append("Vessel consumes dual restriction counters due to LNG + conditioned status")
    results.append(RuleResult(5, "Restriction counting", "Fail" if restriction_fail else "Pass", "; ".join(restriction_notes) if restriction_notes else "Restriction counters remain within operational thresholds."))

    release_path = "Released or unused slots can be routed to carryover, FCFS, special competition, or auction depending on period and demand."
    if period == "Auction":
        release_path = "Request sits in 7-to-2-day dynamic release layer and can be monetized via auction if oversubscribed."
    results.append(RuleResult(6, "Dynamic reallocation", "Pass", release_path))

    market_msg = "Normal direct-booking path."
    market_status = "Pass"
    if available == 0:
        market_msg = "No direct inventory; route to competition / auction / FCFS based on parameterization."
        market_status = "Warn"
    if period == "Auction":
        market_msg = "Auction path enabled for 7-to-2-day late-booking window."
    results.append(RuleResult(7, "Market mechanism", market_status, market_msg))

    return results


def premium_metric(label: str, value: str, delta: str = "") -> None:
    st.markdown(
        f"""
        <div class='metric-card'>
            <div class='metric-label'>{label}</div>
            <div class='metric-value'>{value}</div>
            <div class='metric-delta'>{delta}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_rule_cards(results: List[RuleResult]) -> None:
    cols = st.columns(4)
    for idx, result in enumerate(results):
        status_class = {"Pass": "status-pass", "Warn": "status-warn", "Fail": "status-fail"}[result.status]
        icon = {"Pass": "✅", "Warn": "⚠️", "Fail": "❌"}[result.status]
        detail_points = "".join([f"<li>{p}</li>" for p in RULE_DETAIL_LIBRARY[result.rule_no]])
        with cols[idx % 4]:
            st.markdown(
                f"""
                <div class='section-card' style='height: 280px;'>
                    <div style='font-weight:800; color:{BRAND['ink']}; margin-bottom:4px;'>{icon} Rule {result.rule_no}</div>
                    <div style='font-size:0.88rem; color:{BRAND['slate']}; margin-bottom:8px;'>{result.title}</div>
                    <div class='{status_class}' style='margin-bottom:8px;'>{result.status}</div>
                    <div style='font-size:0.90rem; margin-bottom:8px;'>{result.message}</div>
                    <ul style='padding-left:18px; margin:0; color:{BRAND['slate']}; font-size:0.82rem;'>{detail_points}</ul>
                </div>
                """,
                unsafe_allow_html=True,
            )


def daily_slot_board(day_state: Dict) -> go.Figure:
    rows = []
    for category, config in SLOT_CONFIG.items():
        occupied = day_state["occupied"][category]
        total = config["Total"]
        rows.append({"Category": category, "Status": "Occupied", "Slots": occupied})
        rows.append({"Category": category, "Status": "Available", "Slots": total - occupied})
    df = pd.DataFrame(rows)
    fig = px.bar(
        df,
        x="Category",
        y="Slots",
        color="Status",
        barmode="stack",
        title="Live Daily Slot Board",
        color_discrete_map={"Occupied": BRAND["navy"], "Available": BRAND["gold"]},
    )
    fig.update_layout(height=360, margin=dict(l=10, r=10, t=50, b=10), paper_bgcolor="white", plot_bgcolor="white")
    return fig


def slot_mix_chart() -> go.Figure:
    records = []
    for category, config in SLOT_CONFIG.items():
        for period, value in config.items():
            if period != "Total":
                records.append({"Category": category, "Window": period, "Slots": value})
    df = pd.DataFrame(records)
    fig = px.bar(
        df,
        x="Window",
        y="Slots",
        color="Category",
        barmode="group",
        title="Configured Slot Inventory by Window",
        color_discrete_map={"Neopanamax": BRAND["canal_blue"], "Supers": BRAND["teal"], "Regular": BRAND["gold"]},
    )
    fig.update_layout(height=380, margin=dict(l=10, r=10, t=50, b=10), paper_bgcolor="white", plot_bgcolor="white")
    return fig


def vessel_pipeline_chart() -> go.Figure:
    df = pd.DataFrame(VESSEL_PIPELINE)
    summary = df.groupby(["status"], as_index=False)["requested_fee"].sum()
    fig = px.bar(summary, x="status", y="requested_fee", title="Revenue Exposure by Operational Status", color="status")
    fig.update_layout(height=320, margin=dict(l=10, r=10, t=50, b=10), showlegend=False, paper_bgcolor="white", plot_bgcolor="white")
    return fig


def event_timeline_chart() -> go.Figure:
    df = pd.DataFrame(SLOT_EVENT_LEDGER)
    df["order"] = range(1, len(df) + 1)
    fig = px.scatter(
        df,
        x="timestamp",
        y="slot_id",
        color="status",
        size=[14] * len(df),
        hover_data=["event", "channel"],
        title="Slot Event Timeline",
        color_discrete_sequence=[BRAND["canal_blue"], BRAND["gold"], BRAND["teal"], BRAND["navy"]],
    )
    fig.update_traces(marker=dict(line=dict(width=1, color="white")))
    fig.update_layout(height=340, margin=dict(l=10, r=10, t=50, b=10), paper_bgcolor="white", plot_bgcolor="white")
    return fig


def run_standard_scenario(request: Dict) -> Tuple[str, List[RuleResult]]:
    results = evaluate_rules(request, st.session_state.day_state)
    failed_rules = [r for r in results if r.status == "Fail"]
    if failed_rules:
        append_audit("Rules Engine", "Change Date validation", f"Rejected due to Rule {failed_rules[0].rule_no}")
        return "Rejected", results

    st.session_state.day_state["released_slots"].append(
        {
            "date": request["current_date"],
            "category": request["category"],
            "direction": request["direction"],
            "path": "Special Competition / FCFS evaluation",
        }
    )
    append_audit("Booking Coordinator", "Approve change date", f"Changed from {request['current_date']} to {request['new_date']}")
    append_audit("Dynamic Slot Manager", "Released prior date", "Sent released slot to post-release decisioning")
    append_audit("Billing", "Recalculate fees", "Change-date financial impact ready")
    return "Approved", results


def run_competition_scenario() -> Dict:
    ranked = sorted(COMPETITION_APPLICANTS, key=lambda x: (x["ranking"], -x["prior_bookings"], -x["eta_variance_hr"]), reverse=True)
    winner = ranked[0]
    st.session_state.competition_run = True
    st.session_state.day_state["released_slots"].append(
        {
            "date": "2026-03-15",
            "category": "Neopanamax",
            "direction": "North–South",
            "path": "Special Competition",
        }
    )
    append_audit("System", "Generate Special Competition", "Triggered after cancellation-created availability")
    append_audit("Rules Engine", "Validate applicants", "All candidate requests checked for direction, HML, and criteria")
    append_audit("Booking Coordinator", "Publish competition winner", winner["customer"])
    append_audit("Billing / VUMPA / EVTMS", "Downstream sync", "Reservation, fee, and operational updates sent")
    return {"winner": winner, "ranked": ranked}


def run_auction_scenario(high_demand: bool) -> Dict:
    bids = sorted(AUCTION_BIDS, key=lambda x: x["bid"], reverse=True)
    winner = bids[0]
    reserve = BASE_PRICES["Neopanamax"]["high_demand" if high_demand else "auction"]
    st.session_state.auction_run = True
    append_audit("Planner", "Validate auction parameters", "Approved for coordinator publication")
    append_audit("Coordinator", "Publish auction", "Subscribed customers notified")
    append_audit("Auction Engine", "Close auction", f"Winner {winner['customer']} at ${winner['bid']:,}")
    append_audit("Billing / VUMPA / EVTMS", "Auction downstream sync", "Origin set to Auction and charging triggered")
    return {"winner": winner, "reserve": reserve, "bids": bids}


def render_hero(selected_page: str, presenter_mode: bool) -> None:
    st.markdown(
        f"""
        <div class='hero-wrap'>
            <div class='hero-title'>Panama Canal — Enhanced Booking System Demo</div>
            <div class='hero-sub'>Premium no-video operations twin for dynamic slot management, rule-driven allocation, special competition, auction monetization, and audit traceability.</div>
            <div class='chip-row'>
                <div class='chip'>Current module: {selected_page}</div>
                <div class='chip'>Presenter mode: {'On' if presenter_mode else 'Off'}</div>
                <div class='chip'>Scenario date: {st.session_state.day_state['date']}</div>
                <div class='chip'>Direction focus: {st.session_state.day_state['direction']}</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_presenter_note(page: str) -> None:
    st.markdown(
        f"""
        <div class='presenter-note'>
            <div style='font-weight:800; margin-bottom:6px;'>Presenter guidance</div>
            <div style='font-size:0.92rem;'>{PRESENTER_NOTES[page]}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_executive_overview() -> None:
    st.markdown("<div class='story-band'><b>Story:</b> One cockpit to govern slot inventory, enforce booking rules, orchestrate competition and auction paths, and create a defensible audit trail across Panama Canal operations.</div>", unsafe_allow_html=True)
    total_slots = sum(cfg["Total"] for cfg in SLOT_CONFIG.values())
    occupied_slots = sum(st.session_state.day_state["occupied"].values())
    available_slots = total_slots - occupied_slots
    released = len(st.session_state.day_state["released_slots"])

    m1, m2, m3, m4, m5, m6 = st.columns(6)
    with m1:
        premium_metric("Total Daily Slots", str(total_slots), "Configured inventory across all categories")
    with m2:
        premium_metric("Occupied", str(occupied_slots), "Current committed reservations")
    with m3:
        premium_metric("Available", str(available_slots), "Directly bookable without release logic")
    with m4:
        premium_metric("Released Slots", str(released), "Inventory recycled back into dynamic management")
    with m5:
        premium_metric("Competition Status", "Ready" if not st.session_state.competition_run else "Executed", "Governed allocation for released contested slots")
    with m6:
        premium_metric("Auction Status", "Ready" if not st.session_state.auction_run else "Executed", "Revenue optimization in late booking window")

    left, right = st.columns([1.15, 1])
    with left:
        st.plotly_chart(daily_slot_board(st.session_state.day_state), use_container_width=True)
    with right:
        st.plotly_chart(slot_mix_chart(), use_container_width=True)

    lower_left, lower_right = st.columns([1, 1])
    with lower_left:
        st.plotly_chart(vessel_pipeline_chart(), use_container_width=True)
    with lower_right:
        st.plotly_chart(event_timeline_chart(), use_container_width=True)

    st.markdown("### Operating landscape")
    c1, c2 = st.columns([1.15, 1])
    with c1:
        st.dataframe(pd.DataFrame(VESSEL_PIPELINE), use_container_width=True, hide_index=True)
    with c2:
        st.dataframe(pd.DataFrame(INTEGRATION_EVENTS), use_container_width=True, hide_index=True)


def render_rule_engine_console() -> None:
    st.markdown("<div class='story-band'><b>Story:</b> Show how the engine makes a decision, not just what the decision is. This is where explainability and governance become visible.</div>", unsafe_allow_html=True)
    with st.expander("Interactive request attributes", expanded=True):
        request = copy.deepcopy(STANDARD_REQUEST)
        col1, col2, col3, col4 = st.columns(4)
        request["category"] = col1.selectbox("Category", ["Regular", "Supers", "Neopanamax"], index=0)
        request["segment"] = col1.selectbox("Segment", ["Full Container", "LNG", "LPG", "Vehicle Carrier/RoRo"], index=3)
        request["days_before_transit"] = col2.slider("Days before transit", 2, 730, 12)
        request["lotsa"] = col2.toggle("LoTSA flag", value=False)
        request["hml"] = col3.selectbox("HML", ["C", "D", "M"], index=0)
        request["same_customer_daily_slots"] = col3.slider("Customer daily slots", 0, 3, 1)
        request["lng"] = col4.toggle("LNG vessel", value=False)
        request["loa_ok"] = col4.toggle("LOA within limit", value=True)
        request["beam_ok"] = col4.toggle("Beam within limit", value=True)
        request["draft_ok"] = col4.toggle("Draft within limit", value=True)

    results = evaluate_rules(request, st.session_state.day_state)
    render_rule_cards(results)

    table_df = pd.DataFrame(
        [
            {
                "Rule": f"Rule {r.rule_no}",
                "Description": RULE_DESCRIPTIONS[r.rule_no],
                "Status": r.status,
                "Decision output": r.message,
                "Nth-level detail": " | ".join(RULE_DETAIL_LIBRARY[r.rule_no]),
            }
            for r in results
        ]
    )
    st.markdown("### Rule decision trace")
    st.dataframe(table_df, use_container_width=True, hide_index=True)


def render_standard_booking() -> None:
    st.markdown("<div class='story-band'><b>Story:</b> Demonstrate the most routine but operationally sensitive flow: a change-date request that preserves compliance, releases old inventory, and cascades downstream updates.</div>", unsafe_allow_html=True)
    left, right = st.columns([0.95, 1.15])
    with left:
        st.markdown("### Request baseline")
        st.dataframe(pd.DataFrame([STANDARD_REQUEST]).T.rename(columns={0: "Value"}), use_container_width=True)
        if st.button("Run Standard Booking Scenario", use_container_width=True):
            outcome, results = run_standard_scenario(copy.deepcopy(STANDARD_REQUEST))
            st.session_state.standard_run = True
            st.session_state.standard_outcome = outcome
            st.session_state.standard_results = results

    with right:
        if st.session_state.get("standard_run"):
            st.markdown(f"### Outcome: <span style='color:{BRAND['success'] if st.session_state.standard_outcome == 'Approved' else BRAND['danger']}'>{st.session_state.standard_outcome}</span>", unsafe_allow_html=True)
            render_rule_cards(st.session_state.standard_results)
            walkthrough = pd.DataFrame(
                [
                    {"Step": 1, "Action": "Customer submits change-date request", "Operational meaning": "Reservation update request enters orchestrated validation path"},
                    {"Step": 2, "Action": "Rules engine validates eligibility", "Operational meaning": "Checks window, HML, restrictions, and slot availability"},
                    {"Step": 3, "Action": "Coordinator approves compliant request", "Operational meaning": "Human-in-loop can confirm or intervene"},
                    {"Step": 4, "Action": "Reservation rewritten to new date", "Operational meaning": "Operational and financial records are refreshed"},
                    {"Step": 5, "Action": "Previous slot released", "Operational meaning": "Dynamic Slot Manager decides whether to route to FCFS, competition, or auction"},
                    {"Step": 6, "Action": "Downstream sync", "Operational meaning": "Billing / VUMPA / EVTMS receive aligned updates"},
                ]
            )
            st.dataframe(walkthrough, use_container_width=True, hide_index=True)
        else:
            st.info("Run the scenario to populate the operational walkthrough.")


def render_competition_console() -> None:
    st.markdown("<div class='story-band'><b>Story:</b> A released slot creates value only if the system can republish it fairly and quickly. This screen shows governed competition with recommendation plus coordinator control.</div>", unsafe_allow_html=True)
    left, right = st.columns([1, 1.2])
    with left:
        st.write("A cancellation creates one North–South Neopanamax slot with no prior direct availability, triggering a special competition for the next configured release cycle.")
        if st.button("Trigger Special Competition", use_container_width=True):
            st.session_state.competition_result = run_competition_scenario()
        st.dataframe(pd.DataFrame(COMPETITION_APPLICANTS), use_container_width=True, hide_index=True)

    with right:
        if st.session_state.get("competition_result"):
            result = st.session_state.competition_result
            st.success(f"Winner published: {result['winner']['customer']} (ranking {result['winner']['ranking']})")
            ranking_df = pd.DataFrame(result["ranked"])
            fig = px.bar(
                ranking_df,
                x="customer",
                y="ranking",
                color="segment",
                title="Competition Ranking Recommendation",
                color_discrete_sequence=[BRAND["canal_blue"], BRAND["teal"], BRAND["gold"], BRAND["navy"]],
            )
            fig.update_layout(height=350, margin=dict(l=10, r=10, t=50, b=10), paper_bgcolor="white", plot_bgcolor="white")
            st.plotly_chart(fig, use_container_width=True)
            walkthrough = pd.DataFrame(
                [
                    {"Stage": "Release detected", "Detail": "Cancellation frees slot and creates special competition shell"},
                    {"Stage": "Eligibility filtered", "Detail": "Direction, HML, and parameter criteria applied"},
                    {"Stage": "Ranking recommended", "Detail": "System orders candidates using configured preference logic"},
                    {"Stage": "Coordinator decision", "Detail": "Accept recommendation or choose another compliant candidate"},
                    {"Stage": "Winner published", "Detail": "Remaining applications are auto-rejected and messaging triggered"},
                    {"Stage": "Downstream sync", "Detail": "Billing, VUMPA, and EVTMS updated with final reservation state"},
                ]
            )
            st.dataframe(walkthrough, use_container_width=True, hide_index=True)
        else:
            st.info("Trigger the competition flow to display ranking and downstream actions.")


def render_auction_console() -> None:
    st.markdown("<div class='story-band'><b>Story:</b> This is the monetization path for late released inventory. The system preserves operational compliance while maximizing price realization in the 7-to-2-day window.</div>", unsafe_allow_html=True)
    high_demand = st.toggle("High-demand day", value=True)
    col1, col2 = st.columns([1, 1.15])
    with col1:
        st.write("Planner validates auction parameters, the coordinator publishes the slot, customers bid, and the winner receives a pre-filled reservation with origin = Auction.")
        if st.button("Run Auction Scenario", use_container_width=True):
            st.session_state.auction_result = run_auction_scenario(high_demand)
        st.dataframe(pd.DataFrame(AUCTION_BIDS), use_container_width=True, hide_index=True)

    with col2:
        if st.session_state.get("auction_result"):
            result = st.session_state.auction_result
            reserve = result["reserve"]
            winner = result["winner"]
            st.success(f"Winner: {winner['customer']} at ${winner['bid']:,} | Reserve/reference price ${reserve:,}")
            bids_df = pd.DataFrame(result["bids"])
            fig = go.Figure()
            fig.add_trace(go.Bar(x=bids_df["customer"], y=bids_df["bid"], name="Bid", marker_color=BRAND["canal_blue"]))
            fig.add_hline(y=reserve, line_dash="dash", line_color=BRAND["gold"], annotation_text="Reserve / reference price")
            fig.update_layout(height=350, margin=dict(l=10, r=10, t=50, b=10), title="Auction Bid Ladder", paper_bgcolor="white", plot_bgcolor="white")
            st.plotly_chart(fig, use_container_width=True)
            waterfall = pd.DataFrame(
                [
                    {"Stage": "Slot published", "Price signal": reserve, "Meaning": "Reference value set"},
                    {"Stage": "Bid 1", "Price signal": 145000, "Meaning": "Initial monetization uplift"},
                    {"Stage": "Bid 2", "Price signal": 160000, "Meaning": "Premium intensity rises"},
                    {"Stage": "Bid 3", "Price signal": 180000, "Meaning": "Competitive premium established"},
                    {"Stage": "Final winning bid", "Price signal": 250000, "Meaning": "Highest willing price captured"},
                ]
            )
            st.dataframe(waterfall, use_container_width=True, hide_index=True)
        else:
            st.info("Run the auction to show the bid ladder and winning reservation outcome.")


def render_history_console() -> None:
    st.markdown("<div class='story-band'><b>Story:</b> A slot behaves like a governed operational asset. This screen shows how ownership, price, penalties, and reallocations evolve through time.</div>", unsafe_allow_html=True)
    df = pd.DataFrame(PRICE_HISTORY).sort_values("event_order")
    left, right = st.columns([1.25, 1])
    with left:
        fig = px.line(
            df,
            x="event_order",
            y="price",
            markers=True,
            color="customer",
            title="Price Evolution Across Slot Ownership Changes",
            hover_data=["event", "stage", "detail"],
        )
        fig.update_layout(height=360, margin=dict(l=10, r=10, t=50, b=10), paper_bgcolor="white", plot_bgcolor="white")
        fig.update_xaxes(tickvals=df["event_order"], ticktext=df["event"])
        st.plotly_chart(fig, use_container_width=True)
    with right:
        st.dataframe(df[["event", "customer", "stage", "price", "owner_status", "detail"]], use_container_width=True, hide_index=True)

    ledger_df = pd.DataFrame(SLOT_EVENT_LEDGER)
    st.markdown("### Slot event ledger")
    st.dataframe(ledger_df, use_container_width=True, hide_index=True)


def render_audit_console() -> None:
    st.markdown("<div class='story-band'><b>Story:</b> The demo closes the loop by proving traceability — who acted, what was changed, which system was informed, and what the final operational consequence was.</div>", unsafe_allow_html=True)
    left, right = st.columns([1.2, 0.8])
    with left:
        if not st.session_state.audit_log:
            st.info("No actions logged yet. Run one or more scenarios to populate the operational audit trail.")
        else:
            st.dataframe(pd.DataFrame(st.session_state.audit_log), use_container_width=True, hide_index=True)
    with right:
        st.dataframe(pd.DataFrame(INTEGRATION_EVENTS), use_container_width=True, hide_index=True)
        st.markdown("### Why this matters")
        st.write("- Fewer manual handoffs in slot release decisions")
        st.write("- Faster publication of competition and auction events")
        st.write("- Stronger financial traceability for fees and penalties")
        st.write("- Clear human-in-loop accountability for planner and coordinator")


def presenter_controls() -> str:
    with st.sidebar:
        st.header("Demo Controls")
        st.session_state.presenter_mode = st.toggle("Guided presenter mode", value=st.session_state.presenter_mode)

        if st.session_state.presenter_mode:
            current_index = st.session_state.story_step
            st.session_state.selected_scenario = PRESENTER_FLOW[current_index]
            st.progress((current_index + 1) / len(PRESENTER_FLOW), text=f"Presenter step {current_index + 1} of {len(PRESENTER_FLOW)}")
            prev_col, next_col = st.columns(2)
            with prev_col:
                if st.button("◀ Prev", use_container_width=True) and current_index > 0:
                    st.session_state.story_step -= 1
                    st.rerun()
            with next_col:
                if st.button("Next ▶", use_container_width=True) and current_index < len(PRESENTER_FLOW) - 1:
                    st.session_state.story_step += 1
                    st.rerun()
        else:
            page = st.radio("Select module", PRESENTER_FLOW, index=PRESENTER_FLOW.index(st.session_state.selected_scenario))
            st.session_state.selected_scenario = page
            st.session_state.story_step = PRESENTER_FLOW.index(page)

        st.divider()
        st.caption("Suggested demo arc: Overview → Rule Engine → Standard Booking → Competition → Auction → Slot History → Audit Trail")
        if st.button("Reset demo state", use_container_width=True):
            for key in list(st.session_state.keys()):
                del st.session_state[key]
            st.rerun()

    return st.session_state.selected_scenario


def main() -> None:
    inject_css()
    init_state()

    page = presenter_controls()
    render_hero(page, st.session_state.presenter_mode)
    if st.session_state.presenter_mode:
        render_presenter_note(page)
        st.write("")

    if page == "Executive Overview":
        render_executive_overview()
    elif page == "Rule Engine Console":
        render_rule_engine_console()
    elif page == "Standard Booking Use Case":
        render_standard_booking()
    elif page == "Special Competition":
        render_competition_console()
    elif page == "Auction Simulator":
        render_auction_console()
    elif page == "Slot History":
        render_history_console()
    elif page == "Audit Trail":
        render_audit_console()


if __name__ == "__main__":
    main()
