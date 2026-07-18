import os
from typing import List, Optional
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from langchain_core.messages import HumanMessage, AIMessage

from backend.app.agent import app_graph
from backend.app.db import (
    get_loans,
    update_loan_status,
    MOCK_LOANS,
    LoanApplication,
)

app = FastAPI(title="LangGraph Loan Approval Agent API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ChatRequest(BaseModel):
    message: str
    thread_id: str


class ActionRequest(BaseModel):
    action: str   # "approve" or "reject"
    reason: str


class ChatResponse(BaseModel):
    message: str
    stage: str
    status: str
    reason: str
    collection_step: Optional[str] = None
    user_name: Optional[str] = None
    loan_amount: float = 0.0
    cibil_score: int = 0
    income: float = 0.0
    debts: float = 0.0
    loan_id: Optional[str] = None
    next_step: Optional[str] = None


def _extract_response(values: dict, next_nodes) -> ChatResponse:
    """Build a ChatResponse from LangGraph state values."""
    messages = values.get("messages", [])
    assistant_reply = "Processing your request…"
    for msg in reversed(messages):
        if isinstance(msg, AIMessage) and msg.content:
            assistant_reply = msg.content
            break

    next_step = next_nodes[0] if next_nodes else None

    return ChatResponse(
        message=assistant_reply,
        stage=values.get("current_stage", "collecting_info"),
        status=values.get("approval_status", "pending_details"),
        reason=values.get("decision_reason", ""),
        collection_step=values.get("collection_step"),
        user_name=values.get("user_name"),
        loan_amount=values.get("loan_amount") or 0.0,
        cibil_score=values.get("cibil_score") or 0,
        income=values.get("monthly_income") or 0.0,
        debts=values.get("existing_debts") or 0.0,
        loan_id=values.get("loan_id"),
        next_step=next_step,
    )


@app.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest):
    thread_id = request.thread_id
    config = {"configurable": {"thread_id": thread_id}}

    # Check if graph is paused at human_approval
    current_state = app_graph.get_state(config)
    if current_state and current_state.next and "human_approval" in current_state.next:
        v = current_state.values
        return ChatResponse(
            message=(
                f"Your loan application of **${(v.get('loan_amount') or 0):,.0f}** is currently "
                f"**awaiting senior underwriter review**. Please wait for an administrator to act."
            ),
            stage=v.get("current_stage", "awaiting_approval"),
            status=v.get("approval_status", "pending_human_approval"),
            reason=v.get("decision_reason", ""),
            collection_step=v.get("collection_step"),
            user_name=v.get("user_name"),
            loan_amount=v.get("loan_amount") or 0.0,
            cibil_score=v.get("cibil_score") or 0,
            income=v.get("monthly_income") or 0.0,
            debts=v.get("existing_debts") or 0.0,
            loan_id=v.get("loan_id"),
            next_step="human_approval",
        )

    # Determine initial state for new threads
    is_new_thread = not current_state or not current_state.values
    initial_input: dict
    if is_new_thread:
        initial_input = {
            "messages": [HumanMessage(content=request.message)],
            "collection_step": "name",
            "approval_status": "pending_details",
            "current_stage": "collecting_info",
            "decision_reason": "",
            "thread_id": thread_id,
        }
    else:
        initial_input = {"messages": [HumanMessage(content=request.message)]}

    try:
        events = app_graph.stream(initial_input, config, stream_mode="values")
        last_event = None
        for event in events:
            last_event = event

        if not last_event:
            raise HTTPException(status_code=500, detail="Graph returned no events.")

        next_state = app_graph.get_state(config)
        return _extract_response(last_event, next_state.next if next_state else [])

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Agent error: {e}")


@app.get("/loans", response_model=List[LoanApplication])
async def list_loans():
    return get_loans()


@app.get("/loans/pending", response_model=List[LoanApplication])
async def list_pending_loans():
    return [l for l in get_loans() if l.status == "pending_human_approval"]


@app.post("/loans/{loan_id}/action")
async def take_loan_action(loan_id: str, request: ActionRequest):
    action = request.action.lower()
    reason = request.reason

    if action not in ("approve", "reject"):
        raise HTTPException(status_code=400, detail="action must be 'approve' or 'reject'")
    if loan_id not in MOCK_LOANS:
        raise HTTPException(status_code=404, detail="Loan not found")

    loan   = MOCK_LOANS[loan_id]
    config = {"configurable": {"thread_id": loan.thread_id}}

    state = app_graph.get_state(config)
    if not state or not state.next or "human_approval" not in state.next:
        raise HTTPException(
            status_code=400,
            detail=f"Loan is not awaiting human approval. Next: {state.next if state else None}",
        )

    new_status = "approved" if action == "approve" else "rejected"
    full_reason = f"{'Approved' if action == 'approve' else 'Rejected'} by Senior Underwriter. Notes: {reason}"

    app_graph.update_state(
        config,
        {"approval_status": new_status, "decision_reason": full_reason, "current_stage": "finalized"},
        as_node="underwrite",
    )

    events = app_graph.stream(None, config, stream_mode="values")
    final_event = None
    for event in events:
        final_event = event

    update_loan_status(loan_id, status=new_status, reason=full_reason)

    return {"status": "success", "loan": MOCK_LOANS[loan_id]}


@app.get("/loans/{thread_id}/state")
async def get_loan_state(thread_id: str):
    config = {"configurable": {"thread_id": thread_id}}
    state  = app_graph.get_state(config)
    if not state or not state.values:
        return {"status": "not_started"}

    v = state.values
    return {
        "stage":           v.get("current_stage", "collecting_info"),
        "status":          v.get("approval_status", "pending_details"),
        "reason":          v.get("decision_reason", ""),
        "collection_step": v.get("collection_step"),
        "user_name":       v.get("user_name"),
        "loan_amount":     v.get("loan_amount") or 0.0,
        "cibil_score":     v.get("cibil_score") or 0,
        "income":          v.get("monthly_income") or 0.0,
        "debts":           v.get("existing_debts") or 0.0,
        "loan_id":         v.get("loan_id"),
        "next_step":       state.next[0] if state.next else None,
    }
