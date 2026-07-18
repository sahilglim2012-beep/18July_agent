import uuid
from datetime import datetime
from typing import Dict, List, Optional
from pydantic import BaseModel

class UserProfile(BaseModel):
    user_id: str
    name: str
    cibil_score: int
    monthly_income: float
    existing_debts: float

class LoanApplication(BaseModel):
    id: str
    user_id: str
    user_name: str
    amount: float
    cibil_score: int
    income: float
    debts: float
    status: str  # "pending_details", "pending_human_approval", "approved", "rejected"
    decision_reason: str = ""
    thread_id: str
    created_at: str

# Mock Database
MOCK_USERS: Dict[str, UserProfile] = {
    "sahil": UserProfile(
        user_id="sahil",
        name="Sahil Kukreja",
        cibil_score=780,
        monthly_income=150000.0,
        existing_debts=20000.0
    ),
    "jane": UserProfile(
        user_id="jane",
        name="Jane Doe",
        cibil_score=680,
        monthly_income=80000.0,
        existing_debts=10000.0
    ),
    "john": UserProfile(
        user_id="john",
        name="John Smith",
        cibil_score=540,
        monthly_income=60000.0,
        existing_debts=5000.0
    ),
    "alice": UserProfile(
        user_id="alice",
        name="Alice Cooper",
        cibil_score=820,
        monthly_income=350000.0,
        existing_debts=40000.0
    )
}

MOCK_LOANS: Dict[str, LoanApplication] = {}

def get_user_profile(user_id: str) -> Optional[UserProfile]:
    normalized_id = user_id.lower().strip()
    # Simple check for keys
    if normalized_id in MOCK_USERS:
        return MOCK_USERS[normalized_id]
    
    # Generate mock profile for new users
    import random
    # Generate CIBIL based on name hash to be deterministic but different
    score_hash = sum(ord(c) for c in normalized_id)
    cibil = 600 + (score_hash % 250) # 600 to 850
    income = 50000.0 + ((score_hash * 123) % 250000) # 50k to 300k
    debts = income * (0.1 + (score_hash % 30) / 100.0) # 10% to 40% of income
    
    profile = UserProfile(
        user_id=normalized_id,
        name=user_id.title(),
        cibil_score=cibil,
        monthly_income=round(income, 2),
        existing_debts=round(debts, 2)
    )
    MOCK_USERS[normalized_id] = profile
    return profile

def create_loan_application(
    user_id: str, 
    amount: float, 
    thread_id: str,
    status: str = "pending_details",
    decision_reason: str = ""
) -> LoanApplication:
    profile = get_user_profile(user_id)
    loan_id = str(uuid.uuid4())[:8]
    loan = LoanApplication(
        id=loan_id,
        user_id=user_id,
        user_name=profile.name,
        amount=amount,
        cibil_score=profile.cibil_score,
        income=profile.monthly_income,
        debts=profile.existing_debts,
        status=status,
        decision_reason=decision_reason,
        thread_id=thread_id,
        created_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    )
    MOCK_LOANS[loan_id] = loan
    return loan

def get_loans() -> List[LoanApplication]:
    return list(MOCK_LOANS.values())

def update_loan_status(loan_id: str, status: str, reason: str = "") -> Optional[LoanApplication]:
    if loan_id in MOCK_LOANS:
        MOCK_LOANS[loan_id].status = status
        if reason:
            MOCK_LOANS[loan_id].decision_reason = reason
        return MOCK_LOANS[loan_id]
    return None
