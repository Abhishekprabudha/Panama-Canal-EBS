import copy
from dataclasses import dataclass
from typing import Dict, List, Tuple

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

st.set_page_config(page_title="Panama Canal EBS Demo", layout="wide")

# -----------------------------
# Demo data aligned to uploaded scenario docs
# -----------------------------
SLOT_CONFIG = {
    "Neopanamax": {"Special Period": 1, "Period 1 (90 Days)": 0, "LoTSA ≤50 Days": 3, "Period 1A (30–15 Days)": 3, "Period 2 (14–8 Days)": 2, "Auctions": 1, "Total": 10},
    "Supers": {"Special Period": 3, "Period 1 (90 Days)": 6, "LoTSA ≤50 Days": 0, "Period 1A (30–15 Days)": 0, "Period 2 (14–8 Days)": 10, "Auctions": 1, "Total": 20},
    "Regular": {"Special Period": 2, "Period 1 (90 Days)": 1, "LoTSA ≤50 Days": 0, "Period 1A (30–15 Days)": 0, "Period 2 (14–8 Days)": 2, "Auctions": 1, "Total": 6},
}

BASE_PRICES = {
    "Neopanamax": {"standard": 100000, "auction": 100000, "high_demand": 110000},
    "Supers": {"standard": 50000, "auction": 55000, "high_demand": 55000},
    "Regular": {"standard": 12000, "auction": 15000, "high_demand": 15000},
}

PERIOD_PRIORITY = {
    "Period 1A (30–15 Days)": ["Full Container", "LNG", "LPG", "Vehicle Carrier/RoRo"],
    "default": ["Full Container", "LNG", "LPG", "Vehicle Carrier/RoRo"],
}

RULE_DESCRIPTIONS = {
    0: "Hard safety & operational constraints: direction caps, daylight caps, LNG caps, HML and dimensional eligibility.",
    1: "Category-based base slot allocation by period and vessel category.",
    2: "Period eligibility by booking window: Special Period, Period 1, LoTSA, Period 1A, Period 2, Auction.",
    3: "Priority order inside a period, especially for contested inventory.",
    4: "Customer-code limits and product-specific restrictions.",
    5: "Restriction-based slot counting, including double-counted restricted vessels and conditioned slots.",
    6: "Dynamic reallocation, carryover, release to FCFS, special competition, or auction.",
    7: "Market mechanism selection when demand exceeds supply: auction, FCFS, special competition.",
}

DEFAULT_DAY_STATE = {
    "date": "2026-03-15",
    "direction": "North–South",
    "occupied": {
        "Neopanamax": 8,
        "Supers": 15,
        "Regular": 4,
    },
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
    {"customer": "Atlantic Blue", "ranking": 92, "segment": "Full Container", "hml": "C", "valid": True},
    {"customer": "Pacific East", "ranking": 86, "segment": "LNG", "hml": "C", "valid": True},
    {"customer": "Canal Bridge", "ranking": 81, "segment": "Vehicle Carrier/RoRo", "hml": "D", "valid": True},
]

AUCTION_BIDS = [
    {"customer": "Global Maritime", "bid": 250000, "valid": True},
    {"customer": "BlueWave Carriers", "bid": 180000, "valid": True},
    {"customer": "OceanLink Group", "bid": 160000, "valid": True},
]

PRICE_HISTORY = [
    {"event": "Initial allocation", "customer": "OceanLine Corp.", "stage": "Period 1A", "price": 100000, "detail": "Standard Neopanamax fee"},
    {"event": "Substitution", "customer": "OceanLine Corp.", "stage": "6 days", "price": 160000, "detail": "60% tariff applied on booking fee"},
    {"event": "Cancellation", "customer": "Customer B", "stage": "5 days", "price": 80000, "detail": "80% cancellation fee"},
    {"event": "Auction win", "customer": "Global Maritime", "stage": "High demand", "price": 250000, "detail": "Winning auction bid"},
    {"event": "Swap", "customer": "Global Maritime", "stage": "4 days", "price": 252500, "detail": "1% swap fee"},
    {"event": "Final auction win", "customer": "BlueWave Carriers", "stage": "Re-auction", "price": 180000, "detail": "Reallocated released slot"},
]


@dataclass
class RuleResult:
    rule_no: int
    title: str
    status: str
    message: str


def init_state() -> None:
    if "day_state" not in st.session_state:
        st.session_state.day_state = copy.deepcopy(DEFAULT_DAY_STATE)
    if "audit_log" not in st.session_state:
        st.session_state.audit_log = []
    if "competition_run" not in st.session_state:
        st.session_state.competition_run = False
    if "auction_run" not in st.session_state:
        st.session_state.auction_run = False
    if "standard_run" not in st.session_state:
        st.session_state.standard_run = False
    if "selected_scenario" not in st.session_state:
        st.session_state.selected_scenario = "Executive Overview"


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

    # Rule 0
    hard_failures = []
    if not request.get("loa_ok", True):
        hard_failures.append("LOA exceeds allowed limit")
    if not request.get("beam_ok", True):
        hard_failures.append("beam exceeds allowed limit")
    if not request.get("draft_ok", True):
        hard_failures.append("draft exceeds allowed limit")
    if category == "Neopanamax" and request["hml"] == "M":
        hard_failures.append("HML=M blocks swaps/substitutions/date change participation")
    if category == "Neopanamax" and request.get("lng", False) and day_state["restricted"]["lng_total"] >= 2:
        hard_failures.append("daily LNG limit reached")
    results.append(RuleResult(0, "Hard safety & operational constraints", "Fail" if hard_failures else "Pass", "; ".join(hard_failures) if hard_failures else "All hard constraints satisfied."))

    # Rule 1
    results.append(RuleResult(1, "Category-based base slot allocation", "Pass" if available > 0 else "Warn", f"{category}: {available} slot(s) currently available out of {total_capacity}."))

    # Rule 2
    period_ok = period != "Out of window"
    if category in ["Supers", "Regular"] and period in ["LoTSA ≤50 Days", "Period 1A (30–15 Days)"]:
        period_ok = False
    results.append(RuleResult(2, "Period eligibility", "Pass" if period_ok else "Fail", f"Derived booking window: {period}."))

    # Rule 3
    priority_list = PERIOD_PRIORITY.get(period, PERIOD_PRIORITY["default"])
    priority_rank = priority_list.index(request["segment"]) + 1 if request["segment"] in priority_list else len(priority_list) + 1
    results.append(RuleResult(3, "Priority order within period", "Pass", f"Segment {request['segment']} priority rank in {period}: {priority_rank}."))

    # Rule 4
    customer_limit_fail = category == "Supers" and request.get("same_customer_daily_slots", 0) >= 2 and period != "Auction"
    results.append(RuleResult(4, "Customer-code limits", "Fail" if customer_limit_fail else "Pass", "Customer daily slot cap reached." if customer_limit_fail else f"Customer has {request.get('same_customer_daily_slots', 0)} slot(s) today; within threshold."))

    # Rule 5
    restriction_notes = []
    restriction_fail = False
    if category == "Neopanamax" and period == "Period 2 (14–8 Days)" and request["hml"] != "C":
        restriction_fail = True
        restriction_notes.append("Conditioned Period 2 Neopanamax slot only valid for HML=C")
    if category == "Regular" and request["hml"] in ["D", "M"] and day_state["restricted"]["regular_restricted_total"] >= 2:
        restriction_fail = True
        restriction_notes.append("Restricted regular vessel daily cap reached")
    if category == "Neopanamax" and request.get("lng", False) and request["hml"] in ["D", "M"]:
        restriction_notes.append("Counts as double restriction for LNG")
    results.append(RuleResult(5, "Restriction-based slot counting", "Fail" if restriction_fail else "Pass", "; ".join(restriction_notes) if restriction_notes else "Restriction counters remain within daily thresholds."))

    # Rule 6
    release_path = "Released dates can flow to carryover, FCFS, Special Competition, or Auction depending on period and demand."
    if period == "Auction":
        release_path = "Request sits in 7-to-2-day dynamic release layer and can be auctioned if oversubscribed."
    results.append(RuleResult(6, "Dynamic reallocation & carryover", "Pass", release_path))

    # Rule 7
    market_msg = "Normal booking path."
    market_status = "Pass"
    if available == 0:
        market_msg = "No direct inventory; route to competition / auction / FCFS based on parameterization."
        market_status = "Warn"
    if period == "Auction":
        market_msg = "Auction path enabled for 7-to-2-day window."
    results.append(RuleResult(7, "Market mechanisms", market_status, market_msg))

    return results


def render_rule_cards(results: List[RuleResult]) -> None:
    cols = st.columns(4)
    for idx, result in enumerate(results):
        with cols[idx % 4]:
            status_icon = {"Pass": "✅", "Warn": "⚠️", "Fail": "❌"}[result.status]
            st.markdown(f"### {status_icon} Rule {result.rule_no}")
            st.caption(result.title)
            st.write(result.message)


def daily_slot_board(day_state: Dict) -> go.Figure:
    rows = []
    for category, config in SLOT_CONFIG.items():
        occupied = day_state["occupied"][category]
        total = config["Total"]
        rows.append({"Category": category, "Status": "Occupied", "Slots": occupied})
        rows.append({"Category": category, "Status": "Available", "Slots": total - occupied})
    df = pd.DataFrame(rows)
    fig = px.bar(df, x="Category", y="Slots", color="Status", barmode="stack", title="Dynamic Slot Board")
    fig.update_layout(height=360, margin=dict(l=10, r=10, t=40, b=10))
    return fig


def render_slot_distribution() -> None:
    records = []
    for category, config in SLOT_CONFIG.items():
        for period, value in config.items():
            if period != "Total":
                records.append({"Category": category, "Window": period, "Slots": value})
    df = pd.DataFrame(records)
    fig = px.bar(df, x="Window", y="Slots", color="Category", barmode="group", title="Configured Slots by Category and Booking Window")
    fig.update_layout(height=380, margin=dict(l=10, r=10, t=40, b=10))
    st.plotly_chart(fig, use_container_width=True)


def run_standard_scenario(request: Dict) -> Tuple[str, List[RuleResult]]:
    results = evaluate_rules(request, st.session_state.day_state)
    failed_rules = [r for r in results if r.status == "Fail"]
    if failed_rules:
        append_audit("Rules Engine", "Change Date validation", f"Rejected due to Rule {failed_rules[0].rule_no}")
        return "Rejected", results

    st.session_state.day_state["released_slots"].append({
        "date": request["current_date"],
        "category": request["category"],
        "direction": request["direction"],
        "path": "Special Competition / FCFS evaluation",
    })
    append_audit("Booking Coordinator", "Approve change date", f"Changed from {request['current_date']} to {request['new_date']}")
    append_audit("Dynamic Slot Manager", "Released prior date", "Sent released slot to post-release decisioning")
    return "Approved", results


def run_competition_scenario() -> Dict:
    ranked = sorted(COMPETITION_APPLICANTS, key=lambda x: (x["ranking"], x["segment"]), reverse=True)
    winner = ranked[0]
    st.session_state.competition_run = True
    st.session_state.day_state["released_slots"].append({
        "date": "2026-03-15",
        "category": "Neopanamax",
        "direction": "North–South",
        "path": "Special Competition",
    })
    append_audit("System", "Generate Special Competition", "Triggered after cancellation-created availability")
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


def render_executive_overview() -> None:
    st.subheader("Executive Overview")
    metrics = st.columns(6)
    total_slots = sum(cfg["Total"] for cfg in SLOT_CONFIG.values())
    occupied_slots = sum(st.session_state.day_state["occupied"].values())
    metrics[0].metric("Total Daily Slots", total_slots)
    metrics[1].metric("Occupied", occupied_slots)
    metrics[2].metric("Available", total_slots - occupied_slots)
    metrics[3].metric("Released Slots", len(st.session_state.day_state["released_slots"]))
    metrics[4].metric("Competition Ready", "1" if not st.session_state.competition_run else "Executed")
    metrics[5].metric("Auction Ready", "1" if not st.session_state.auction_run else "Executed")

    left, right = st.columns([1.3, 1])
    with left:
        st.plotly_chart(daily_slot_board(st.session_state.day_state), use_container_width=True)
    with right:
        render_slot_distribution()

    st.markdown("### What this demo showcases")
    st.write(
        "A no-video EBS operations twin covering dynamic slot management, N-07 rule evaluation, standard booking changes, special competition, auction release, slot ownership history, pricing transitions, and end-to-end auditability."
    )


def render_rule_engine_console() -> None:
    st.subheader("Dynamic Slot Management Rule Engine")
    with st.expander("Request attributes", expanded=True):
        col1, col2, col3 = st.columns(3)
        request = copy.deepcopy(STANDARD_REQUEST)
        request["category"] = col1.selectbox("Category", ["Regular", "Supers", "Neopanamax"], index=0)
        request["segment"] = col1.selectbox("Segment", ["Full Container", "LNG", "LPG", "Vehicle Carrier/RoRo"], index=3)
        request["days_before_transit"] = col1.slider("Days before transit", 2, 730, 12)
        request["lotsa"] = col2.toggle("LoTSA", value=False)
        request["lng"] = col2.toggle("LNG vessel", value=False)
        request["hml"] = col2.selectbox("HML", ["C", "D", "M"], index=0)
        request["same_customer_daily_slots"] = col2.slider("Customer daily slots", 0, 3, 1)
        request["loa_ok"] = col3.toggle("LOA within limit", value=True)
        request["beam_ok"] = col3.toggle("Beam within limit", value=True)
        request["draft_ok"] = col3.toggle("Draft within limit", value=True)

    results = evaluate_rules(request, st.session_state.day_state)
    render_rule_cards(results)

    table_df = pd.DataFrame(
        [{"Rule": f"Rule {r.rule_no}", "Description": RULE_DESCRIPTIONS[r.rule_no], "Status": r.status, "Outcome": r.message} for r in results]
    )
    st.dataframe(table_df, use_container_width=True, hide_index=True)


def render_standard_booking() -> None:
    st.subheader("Standard Booking Use Case")
    st.write("Change Date request for MARINE GLOBAL LINES / MV PACIFIC STAR with system validation, coordinator approval, reservation update, and released-slot post-processing.")

    col1, col2 = st.columns([1, 1.1])
    with col1:
        st.markdown("#### Baseline request")
        st.json(STANDARD_REQUEST)
        if st.button("Run Standard Booking Scenario", use_container_width=True):
            outcome, results = run_standard_scenario(copy.deepcopy(STANDARD_REQUEST))
            st.session_state.standard_run = True
            st.session_state.standard_outcome = outcome
            st.session_state.standard_results = results

    with col2:
        if st.session_state.get("standard_run"):
            st.markdown(f"#### Outcome: **{st.session_state.standard_outcome}**")
            render_rule_cards(st.session_state.standard_results)
            st.markdown("##### Process decomposition")
            st.write("1. Customer submits change-date request.")
            st.write("2. Dynamic Slot Manager checks date availability, direction compatibility, HML, dimensional and product restrictions.")
            st.write("3. Coordinator receives approval action only after successful rule validation.")
            st.write("4. Change Date form is generated and reservation is rewritten to the new transit date.")
            st.write("5. Released previous date is evaluated for carryover, FCFS, Special Competition or Auction.")
        else:
            st.info("Run the scenario to populate the walkthrough.")


def render_competition_console() -> None:
    st.subheader("Special Competition Walkthrough")
    left, right = st.columns([1, 1.2])
    with left:
        st.write("A cancellation creates one North–South slot with no prior availability, triggering a Special Competition for the next competition period.")
        if st.button("Trigger Special Competition", use_container_width=True):
            st.session_state.competition_result = run_competition_scenario()

        applicants_df = pd.DataFrame(COMPETITION_APPLICANTS)
        st.dataframe(applicants_df, use_container_width=True, hide_index=True)

    with right:
        if st.session_state.get("competition_result"):
            result = st.session_state.competition_result
            st.success(f"Winner published: {result['winner']['customer']} (ranking {result['winner']['ranking']})")
            ranking_df = pd.DataFrame(result["ranked"])
            fig = px.bar(ranking_df, x="customer", y="ranking", color="segment", title="Competition Ranking Recommendation")
            fig.update_layout(height=350, margin=dict(l=10, r=10, t=40, b=10))
            st.plotly_chart(fig, use_container_width=True)
            st.markdown("##### Workflow depth")
            st.write("1. System detects released inventory and auto-generates competition shell.")
            st.write("2. Booking Coordinator reviews candidate tie-breaker setup and enables publication.")
            st.write("3. Customers submit applications inside the defined timeframe.")
            st.write("4. HML, direction, parameter criteria and ranking logic are validated automatically.")
            st.write("5. Coordinator accepts recommendation or manually selects another compliant candidate.")
            st.write("6. Winner is published; remaining requests are auto-rejected.")
            st.write("7. Billing, VUMPA and EVTMS receive reservation, fee and operational updates.")
        else:
            st.info("Trigger the competition flow to display ranking and downstream actions.")


def render_auction_console() -> None:
    st.subheader("Auction Simulator")
    high_demand = st.toggle("High-demand day", value=True)
    col1, col2 = st.columns([1, 1.15])
    with col1:
        st.write("The 7-to-2-day period is configured for auction. Planner validates parameters, Coordinator publishes, customers bid, and the winning bid creates a pre-filled reservation with origin = Auction.")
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
            fig.add_trace(go.Bar(x=bids_df["customer"], y=bids_df["bid"], name="Bid"))
            fig.add_hline(y=reserve, line_dash="dash", annotation_text="Reserve / reference price")
            fig.update_layout(height=350, margin=dict(l=10, r=10, t=40, b=10), title="Auction Bid Ladder")
            st.plotly_chart(fig, use_container_width=True)
            st.markdown("##### Workflow depth")
            st.write("1. Cancellation or unused capacity releases a slot into the auction-enabled window.")
            st.write("2. Slot is published with traceability to Planner and Coordinator.")
            st.write("3. Planner validates proposed parameters, vessel mix and period conditions.")
            st.write("4. Coordinator publishes the auction and customer notifications are sent.")
            st.write("5. Bids are validated by auction type and operational rules.")
            st.write("6. Winner is selected; reservation is pre-filled with origin 'Auction'.")
            st.write("7. Billing, VUMPA, EVTMS, waiting list, KPI dashboard and reconciliation records are updated.")
        else:
            st.info("Run the auction to show the bid ladder and winning reservation outcome.")


def render_history_console() -> None:
    st.subheader("Slot Ownership & Price History")
    df = pd.DataFrame(PRICE_HISTORY)
    left, right = st.columns([1.2, 1])
    with left:
        fig = px.line(df, x="event", y="price", markers=True, color="customer", title="Price Evolution Across Ownership Changes")
        fig.update_layout(height=360, margin=dict(l=10, r=10, t=40, b=10))
        st.plotly_chart(fig, use_container_width=True)
    with right:
        st.dataframe(df, use_container_width=True, hide_index=True)

    st.markdown("##### Timeline decomposition")
    st.write("1. Initial Neopanamax slot allocated in Period 1A at standard booking fee.")
    st.write("2. Substitution retains customer code but adds tariff-based fee.")
    st.write("3. Cancellation in standard period creates a penalty and returns the slot to dynamic inventory.")
    st.write("4. In the 7-to-2-day window, slot is re-released through auction with high-demand reference logic.")
    st.write("5. Swap in auction period adds 1% service fee on the winning booking value.")
    st.write("6. Late cancellation triggers full-fee consequence and a new auction cycle.")
    st.write("7. Final auction winner creates a new historical price point and completes the audit chain.")


def render_audit_console() -> None:
    st.subheader("Audit Trail & Downstream Events")
    if not st.session_state.audit_log:
        st.info("No actions logged yet. Run one or more scenarios to populate the operational audit trail.")
        return
    st.dataframe(pd.DataFrame(st.session_state.audit_log), use_container_width=True, hide_index=True)

    st.markdown("##### Integration touchpoints reflected in the demo")
    st.write("- Billing: booking fees, penalties, auction values, credits")
    st.write("- VUMPA: visit registration and guarantee alignment")
    st.write("- EVTMS: schedule and operational synchronization")
    st.write("- Planner / Coordinator workflow: publication, approval, manual overrides")


def main() -> None:
    init_state()

    st.title("🚢 Panama Canal — Enhanced Booking System Demo")
    st.caption("Interactive no-video operations twin for Dynamic Slot Management, booking workflows, competition, auction, pricing history, and auditability.")

    with st.sidebar:
        st.header("Demo Navigation")
        page = st.radio(
            "Select module",
            [
                "Executive Overview",
                "Rule Engine Console",
                "Standard Booking Use Case",
                "Special Competition",
                "Auction Simulator",
                "Slot History",
                "Audit Trail",
            ],
        )
        st.session_state.selected_scenario = page
        st.divider()
        if st.button("Reset Demo State", use_container_width=True):
            for key in list(st.session_state.keys()):
                del st.session_state[key]
            st.rerun()
        st.caption("Best shown as a guided click-through: Overview → Rules → Standard Booking → Competition → Auction → Slot History → Audit.")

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
