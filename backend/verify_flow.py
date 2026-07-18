import os
import sys
from langchain_core.messages import HumanMessage, AIMessage

# Add workspace directory to path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.app.agent import app_graph
from backend.app.db import MOCK_LOANS, get_loans

def run_test():
    # Reconfigure stdout to use UTF-8 to prevent emoji errors on Windows terminals
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
        
    print("==================================================")
    print("STARTING PROGRAMMATIC STATE MACHINE VERIFICATION")
    print("==================================================")

    # ----------------------------------------------------
    # TEST 1: Standard Auto-Approval Loan ($500,000)
    # ----------------------------------------------------
    print("\n--- Test Case 1: Automated Underwriting (Amount = $500,000) ---")
    thread_1 = "test_thread_500k"
    config_1 = {"configurable": {"thread_id": thread_1}}
    
    # User initiates request
    msg1 = HumanMessage(content="Hello, I am Sahil and I want a loan of $500,000")
    print("Sending message:", msg1.content)
    
    # Stream the graph execution
    events1 = app_graph.stream(
        {"messages": [msg1], "thread_id": thread_1},
        config_1,
        stream_mode="values"
    )
    
    final_event_1 = None
    for event in events1:
        final_event_1 = event
        
    state_1 = app_graph.get_state(config_1)
    
    assert not state_1.next, f"Expected graph to complete, but next nodes: {state_1.next}"
    assert final_event_1["approval_status"] == "approved", f"Expected approved, got {final_event_1['approval_status']}"
    assert final_event_1["current_stage"] == "finalized", f"Expected finalized, got {final_event_1['current_stage']}"
    print("Result: Auto-Approved successfully!")
    print("Reason:", final_event_1["decision_reason"])

    # ----------------------------------------------------
    # TEST 2: High Value Loan HITL Pause ($1,500,000)
    # ----------------------------------------------------
    print("\n--- Test Case 2: Human-in-the-Loop Interrupt (Amount = $1,500,000) ---")
    thread_2 = "test_thread_1.5m"
    config_2 = {"configurable": {"thread_id": thread_2}}
    
    # User initiates request
    msg2 = HumanMessage(content="Hello, I am Sahil and I want a loan of $1,500,000")
    print("Sending message:", msg2.content)
    
    events2 = app_graph.stream(
        {"messages": [msg2], "thread_id": thread_2},
        config_2,
        stream_mode="values"
    )
    
    final_event_2 = None
    for event in events2:
        final_event_2 = event
        
    state_2 = app_graph.get_state(config_2)
    
    # Verify graph is paused before human_approval
    assert "human_approval" in state_2.next, f"Expected breakpoint before human_approval, but next is {state_2.next}"
    assert final_event_2["approval_status"] == "pending_human_approval", f"Expected status pending_human_approval, got {final_event_2['approval_status']}"
    assert final_event_2["current_stage"] == "awaiting_approval", f"Expected stage awaiting_approval, got {final_event_2['current_stage']}"
    
    print("Result: Graph successfully interrupted at node 'human_approval'!")
    print("Pending decision reason:", final_event_2["decision_reason"])
    
    # Verify loan database record was created
    loan_id = final_event_2["loan_id"]
    assert loan_id in MOCK_LOANS, f"Expected loan to be saved in mock DB under id {loan_id}"
    print(f"Verified Database Entry: Loan ID={loan_id}, Status={MOCK_LOANS[loan_id].status}")

    # ----------------------------------------------------
    # TEST 3: Admin Resolves HITL Breakpoint (Approve)
    # ----------------------------------------------------
    print("\n--- Test Case 3: Admin Actions and Resume ---")
    print("Simulating admin APPROVAL action...")
    
    # Admin updates the LangGraph state
    app_graph.update_state(
        config_2,
        {
            "approval_status": "approved",
            "decision_reason": "Approved by Senior Underwriter Sahil. Credits look fantastic.",
            "current_stage": "finalized"
        },
        as_node="underwrite"
    )
    
    # Resume by sending None input
    resume_events = app_graph.stream(None, config_2, stream_mode="values")
    final_resume_event = None
    for event in resume_events:
        final_resume_event = event
        
    # Verify final completed state
    final_state = app_graph.get_state(config_2)
    assert not final_state.next, f"Expected graph to complete, but next is {final_state.next}"
    assert final_resume_event["approval_status"] == "approved", f"Expected status approved, got {final_resume_event['approval_status']}"
    assert final_resume_event["current_stage"] == "finalized", f"Expected stage finalized, got {final_resume_event['current_stage']}"
    
    # Print the final chatbot response to user
    messages = final_resume_event.get("messages", [])
    assistant_replies = [m for m in messages if isinstance(m, AIMessage)]
    print("Final Response to User:")
    print(assistant_replies[-1].content)
    
    print("\nResult: Graph successfully resumed and completed underwriting decision!")
    print("==================================================")
    print("ALL TESTS PASSED SUCCESSFULLY!")
    print("==================================================")

if __name__ == "__main__":
    run_test()
