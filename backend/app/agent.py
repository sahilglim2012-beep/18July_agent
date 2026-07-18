"""
LangGraph Loan Approval Agent
-------------------------------
Conversational multi-turn agent that:
 1. Greets the user and asks for their full name.
 2. Asks for the requested loan amount.
 3. Asks for their monthly income.
 4. Asks for their total existing monthly debt obligations.
 5. Asks for their CIBIL score (self-reported; a real app would fetch from bureau).
 6. Runs the underwriting engine:
    - CIBIL < 600  → auto-reject
    - DTI > 50%    → auto-reject
    - Amount ≤ 1M  → auto-approve (with interest rate tier)
    - Amount > 1M  → HITL interrupt before final decision
 7. Emits a final decision message.
"""

import os
import re
import uuid
from typing import Annotated, Dict, Any, List, Optional
from typing_extensions import TypedDict

from langchain_core.messages import AIMessage, HumanMessage, BaseMessage
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages
from langgraph.checkpoint.memory import MemorySaver

from backend.app.db import create_loan_application

# ─────────────────────────────────────────────
# State schema
# ─────────────────────────────────────────────
class AgentState(TypedDict):
    messages:               Annotated[List[BaseMessage], add_messages]
    # Collected user fields (None until the user answers that step)
    user_name:              Optional[str]
    loan_amount:            Optional[float]
    monthly_income:         Optional[float]
    existing_debts:         Optional[float]
    cibil_score:            Optional[int]
    # Internal workflow tracking
    collection_step:        str   # "name"|"amount"|"income"|"debts"|"cibil"|"done"
    loan_id:                Optional[str]
    approval_status:        str   # "pending_details"|"pending_human_approval"|"approved"|"rejected"
    decision_reason:        str
    current_stage:          str   # "collecting_info"|"awaiting_approval"|"finalized"
    thread_id:              str

# ─────────────────────────────────────────────
# Helpers: extract typed values from a string
# ─────────────────────────────────────────────

def _parse_amount(text: str) -> Optional[float]:
    """Parse a currency / number from free text."""
    text = text.replace(",", "").replace("$", "").replace("₹", "").replace("Rs", "")
    # Handle shorthand: 1.5M, 15L, 500k
    m = re.search(r"(\d+(?:\.\d+)?)\s*(m|million|lakh|l|k)\b", text, re.IGNORECASE)
    if m:
        val, unit = float(m.group(1)), m.group(2).lower()
        if unit in ("m", "million"):   return val * 1_000_000
        if unit in ("l", "lakh"):      return val * 100_000
        if unit == "k":                return val * 1_000
    # Plain number ≥ 4 digits
    m = re.search(r"\b(\d{4,}(?:\.\d+)?)\b", text)
    if m:
        return float(m.group(1))
    return None

def _parse_int(text: str) -> Optional[int]:
    """Parse the first integer from text."""
    m = re.search(r"\b(\d{3,4})\b", text)
    return int(m.group(1)) if m else None

# ─────────────────────────────────────────────
# Conversation node – the only chatbot turn
# ─────────────────────────────────────────────

QUESTIONS = {
    "name":   "👋 Welcome! I'm your AI Loan Underwriter. To begin, could you please tell me your **full name**?",
    "amount": "Great, {name}! How much would you like to borrow? Please enter the **loan amount** (e.g. 1200000 or 1.2M).",
    "income": "Got it — **${amount:,.0f}** noted. What is your **monthly income** (gross, before tax)?",
    "debts":  "Understood. What are your **total existing monthly debt obligations** (EMIs, credit cards, etc.)? Enter 0 if none.",
    "cibil":  "Almost done! What is your **CIBIL / credit score**? (300–900 range)",
}

def chatbot_node(state: AgentState) -> Dict[str, Any]:
    messages   = state["messages"]
    step       = state.get("collection_step") or "name"
    last_human = next((m.content for m in reversed(messages) if isinstance(m, HumanMessage)), "")
    updates: Dict[str, Any] = {}

    # ── Step machine: process the human reply, then ask the next question ──

    if step == "name":
        # Extract name from the last human message
        name = last_human.strip().title()
        if not name or len(name) < 2:
            name = "there"
        updates["user_name"]       = name
        updates["collection_step"] = "amount"
        reply = QUESTIONS["amount"].format(name=name)

    elif step == "amount":
        amt = _parse_amount(last_human)
        if amt is None or amt <= 0:
            # Ask again
            reply = "🤔 I couldn't parse a valid amount. Please enter the loan amount as a number, e.g. **500000** or **1.5M**."
        else:
            updates["loan_amount"]     = amt
            updates["collection_step"] = "income"
            reply = QUESTIONS["income"].format(amount=amt)

    elif step == "income":
        inc = _parse_amount(last_human)
        if inc is None or inc <= 0:
            reply = "🤔 Please enter your gross monthly income as a number, e.g. **80000**."
        else:
            updates["monthly_income"]  = inc
            updates["collection_step"] = "debts"
            reply = QUESTIONS["debts"]

    elif step == "debts":
        raw = last_human.strip().lower()
        dbt = _parse_amount(last_human) if raw not in ("0", "none", "nil", "no", "nothing") else 0.0
        if dbt is None:
            dbt = 0.0
        updates["existing_debts"]  = dbt
        updates["collection_step"] = "cibil"
        reply = QUESTIONS["cibil"]

    elif step == "cibil":
        score = _parse_int(last_human)
        if score is None or not (300 <= score <= 900):
            reply = "🤔 Please enter a valid CIBIL score between **300** and **900**, e.g. **750**."
        else:
            updates["cibil_score"]     = score
            updates["collection_step"] = "done"
            updates["current_stage"]   = "calculating_eligibility"
            reply = (
                f"✅ **All details collected!** Let me run the underwriting analysis now…\n\n"
                f"| Field | Value |\n"
                f"|---|---|\n"
                f"| Name | {state.get('user_name','—')} |\n"
                f"| Loan Amount | ${(updates.get('loan_amount') or state.get('loan_amount') or 0):,.0f} |\n"
                f"| Monthly Income | ${(updates.get('monthly_income') or state.get('monthly_income') or 0):,.0f} |\n"
                f"| Existing Debts | ${(updates.get('existing_debts') or 0):,.0f}/mo |\n"
                f"| CIBIL Score | {score} |\n\n"
                f"_Running eligibility engine…_"
            )

    else:
        # step == "done" or unexpected — do nothing (let underwrite_node handle it)
        reply = "I have all your details. Processing your application now…"

    updates["messages"] = [AIMessage(content=reply)]
    return updates


# ─────────────────────────────────────────────
# Underwriting node
# ─────────────────────────────────────────────

def underwrite_node(state: AgentState) -> Dict[str, Any]:
    amount  = state.get("loan_amount")  or 0.0
    cibil   = state.get("cibil_score")  or 0
    income  = state.get("monthly_income") or 0.0
    debts   = state.get("existing_debts") or 0.0
    uid     = (state.get("user_name") or "applicant").lower().replace(" ", "_")
    thread  = state.get("thread_id", "default")

    # 1. CIBIL gate
    if cibil >= 750:
        rate, rate_str = 0.085, "8.5% (Prime Rate)"
    elif cibil >= 700:
        rate, rate_str = 0.10,  "10.0% (Standard Rate)"
    elif cibil >= 600:
        rate, rate_str = 0.125, "12.5% (Subprime Rate)"
    else:
        return {
            "approval_status": "rejected",
            "decision_reason": (
                f"Automatically rejected. CIBIL score **{cibil}** is below the minimum "
                f"creditworthiness threshold of **600**. Please improve your credit profile "
                f"before re-applying."
            ),
            "current_stage": "finalized",
        }

    # 2. DTI gate (5-year / 60-month EMI)
    if amount > 0 and income > 0:
        r   = rate / 12
        n   = 60
        emi = amount * r * (1 + r) ** n / ((1 + r) ** n - 1)
        dti = (debts + emi) / income
    else:
        emi, dti = 0.0, 0.0

    if dti > 0.50:
        return {
            "approval_status": "rejected",
            "decision_reason": (
                f"Automatically rejected. The projected Debt-to-Income (DTI) ratio is "
                f"**{dti:.1%}**, which exceeds the maximum permitted ratio of **50%**. "
                f"Estimated monthly EMI: **${emi:,.2f}** + existing debts **${debts:,.2f}** "
                f"against income **${income:,.2f}**."
            ),
            "current_stage": "finalized",
        }

    # 3. High-value HITL gate
    if amount > 1_000_000:
        loan = create_loan_application(
            user_id=uid, amount=amount,
            thread_id=thread,
            status="pending_human_approval",
            decision_reason=(
                f"Amount ${amount:,.0f} exceeds auto-approval limit of $1,000,000. "
                f"Escalated for senior risk underwriter review."
            ),
        )
        return {
            "loan_id":         loan.id,
            "approval_status": "pending_human_approval",
            "decision_reason": (
                f"Your loan request of **${amount:,.0f}** has been escalated for "
                f"**senior underwriter review** (amounts > $1,000,000 require manual approval).\n\n"
                f"An underwriter will review your file shortly."
            ),
            "current_stage": "awaiting_approval",
        }

    # 4. Auto-approve
    loan = create_loan_application(
        user_id=uid, amount=amount,
        thread_id=thread,
        status="approved",
        decision_reason=(
            f"Auto-approved at {rate_str}. "
            f"CIBIL {cibil}, DTI {dti:.1%} — within policy limits."
        ),
    )
    return {
        "loan_id":         loan.id,
        "approval_status": "approved",
        "decision_reason": (
            f"Your loan of **${amount:,.0f}** has been **auto-approved** 🎉\n\n"
            f"| Parameter | Value |\n"
            f"|---|---|\n"
            f"| Interest Rate | {rate_str} |\n"
            f"| Loan Tenure | 60 months (5 years) |\n"
            f"| Monthly EMI | ${emi:,.2f} |\n"
            f"| DTI Ratio | {dti:.1%} |\n"
            f"| CIBIL Score | {cibil} |"
        ),
        "current_stage": "finalized",
    }


# ─────────────────────────────────────────────
# Human-approval node (interrupt fires BEFORE this)
# ─────────────────────────────────────────────

def human_approval_node(state: AgentState) -> Dict[str, Any]:
    # When the graph resumes after admin action, just advance the stage.
    return {"current_stage": "finalized"}


# ─────────────────────────────────────────────
# Final decision node – emit the verdict message
# ─────────────────────────────────────────────

def final_decision_node(state: AgentState) -> Dict[str, Any]:
    status = state.get("approval_status", "unknown")
    reason = state.get("decision_reason", "")
    amount = state.get("loan_amount") or 0.0
    name   = state.get("user_name") or "Applicant"

    if status == "approved":
        msg = (
            f"🎉 **Congratulations, {name}!**\n\n"
            f"Your loan application for **${amount:,.0f}** has been **APPROVED**.\n\n"
            f"{reason}"
        )
    elif status == "rejected":
        msg = (
            f"❌ **Application Declined — {name}**\n\n"
            f"We regret to inform you that your loan request for **${amount:,.0f}** "
            f"could not be approved at this time.\n\n"
            f"**Reason:**\n{reason}"
        )
    else:
        msg = f"⚠️ Application status: **{status}**.\n\n{reason}"

    return {"messages": [AIMessage(content=msg)]}


# ─────────────────────────────────────────────
# Routing logic
# ─────────────────────────────────────────────

def route_chatbot(state: AgentState) -> str:
    """After chatbot, only proceed to underwrite when all fields are collected."""
    if state.get("collection_step") == "done":
        return "underwrite"
    return END   # pause and wait for the next human message


def route_underwrite(state: AgentState) -> str:
    if state.get("approval_status") == "pending_human_approval":
        return "human_approval"
    return "final_decision"


# ─────────────────────────────────────────────
# Build & compile the graph
# ─────────────────────────────────────────────

builder = StateGraph(AgentState)

builder.add_node("chatbot",        chatbot_node)
builder.add_node("underwrite",     underwrite_node)
builder.add_node("human_approval", human_approval_node)
builder.add_node("final_decision", final_decision_node)

builder.add_edge(START, "chatbot")
builder.add_conditional_edges("chatbot", route_chatbot, {
    "underwrite": "underwrite",
    END: END,
})
builder.add_conditional_edges("underwrite", route_underwrite, {
    "human_approval": "human_approval",
    "final_decision": "final_decision",
})
builder.add_edge("human_approval", "final_decision")
builder.add_edge("final_decision", END)

memory    = MemorySaver()
app_graph = builder.compile(
    checkpointer=memory,
    interrupt_before=["human_approval"],
)
