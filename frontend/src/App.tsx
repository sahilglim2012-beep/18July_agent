import React, { useState, useEffect, useRef } from 'react';
import { 
  Send, 
  Bot, 
  User, 
  Activity, 
  Database, 
  DollarSign, 
  ShieldAlert, 
  CheckCircle, 
  XCircle, 
  Users, 
  FileText,
  Clock,
  Sparkles
} from 'lucide-react';

interface Message {
  sender: 'user' | 'assistant';
  content: string;
  id: string;
  timestamp: string;
}

interface Loan {
  id: string;
  user_id: string;
  user_name: string;
  amount: number;
  cibil_score: number;
  income: number;
  debts: number;
  status: 'pending_details' | 'pending_human_approval' | 'approved' | 'rejected';
  decision_reason: string;
  thread_id: string;
  created_at: string;
}

const API_URL = 'http://localhost:8000';

function App() {
  const [threadId] = useState(() => 'thread_' + Math.random().toString(36).substring(2, 11));
  const [messages, setMessages] = useState<Message[]>([
    {
      sender: 'assistant',
      content: "Hello! I am your AI Loan Underwriter. To start, please select one of the mock users from the dropdown below or tell me your Name and the loan amount you are requesting.\n\n*Example:* 'My name is Sahil and I need a loan of $1,500,000.'",
      id: 'welcome',
      timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
    }
  ]);
  const [inputMessage, setInputMessage] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const [loans, setLoans] = useState<Loan[]>([]);
  const [adminReasons, setAdminReasons] = useState<Record<string, string>>({});
  
  // Agent workflow state
  const [agentState, setAgentState] = useState({
    stage: 'collecting_info',
    status: 'pending_details',
    reason: '',
    userId: '',
    userName: '',
    loanAmount: 0,
    cibilScore: 0,
    income: 0,
    debts: 0,
    loanId: '',
    nextStep: ''
  });

  const chatEndRef = useRef<HTMLDivElement>(null);

  // Sync scroll on chat
  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  // Periodic fetch for active loans and admin tasks
  const fetchLoans = async () => {
    try {
      const res = await fetch(`${API_URL}/loans`);
      if (res.ok) {
        const data = await res.json();
        setLoans(data);
      }
    } catch (err) {
      console.error("Error fetching loans:", err);
    }
  };

  useEffect(() => {
    fetchLoans();
    const interval = setInterval(fetchLoans, 3000);
    return () => clearInterval(interval);
  }, []);

  // Sync loan state directly
  useEffect(() => {
    const fetchCurrentState = async () => {
      try {
        const res = await fetch(`${API_URL}/loans/${threadId}/state`);
        if (res.ok) {
          const data = await res.json();
          if (data.status !== 'not_started') {
            setAgentState({
              stage: data.stage,
              status: data.status,
              reason: data.reason,
              userId: data.user_id || '',
              userName: data.user_name || '',
              loanAmount: data.loan_amount || 0,
              cibilScore: data.cibil_score || 0,
              income: data.income || 0,
              debts: data.debts || 0,
              loanId: data.loan_id || '',
              nextStep: data.next_step || ''
            });
          }
        }
      } catch (err) {
        console.error("Error fetching state:", err);
      }
    };
    
    if (messages.length > 1) {
      fetchCurrentState();
    }
  }, [messages, threadId]);

  const handleSendMessage = async (textToSend?: string) => {
    const text = textToSend || inputMessage;
    if (!text.trim() || isLoading) return;

    if (!textToSend) {
      setInputMessage('');
    }

    const userMsg: Message = {
      sender: 'user',
      content: text,
      id: 'msg_' + Date.now(),
      timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
    };

    setMessages(prev => [...prev, userMsg]);
    setIsLoading(true);

    try {
      const res = await fetch(`${API_URL}/chat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: text, thread_id: threadId })
      });

      if (res.ok) {
        const data = await res.json();
        const assistantMsg: Message = {
          sender: 'assistant',
          content: data.message,
          id: 'msg_' + Date.now() + '_reply',
          timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
        };
        setMessages(prev => [...prev, assistantMsg]);
        setAgentState({
          stage: data.stage,
          status: data.status,
          reason: data.reason,
          userId: data.user_id || '',
          userName: data.user_name || '',
          loanAmount: data.loan_amount || 0,
          cibilScore: data.cibil_score || 0,
          income: data.income || 0,
          debts: data.debts || 0,
          loanId: data.loan_id || '',
          nextStep: data.next_step || ''
        });
      } else {
        console.error("Chat API returned error");
      }
    } catch (err) {
      console.error("Error sending message:", err);
    } finally {
      setIsLoading(false);
      fetchLoans();
    }
  };

  const handleQuickSubmit = (name: string, amount: number) => {
    const text = `I am ${name} and I want a loan of $${amount.toLocaleString()}`;
    handleSendMessage(text);
  };

  const handleAdminAction = async (loanId: string, action: 'approve' | 'reject') => {
    const reason = adminReasons[loanId] || `Senior review decision: ${action.toUpperCase()}`;
    
    try {
      const res = await fetch(`${API_URL}/loans/${loanId}/action`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action, reason })
      });
      
      if (res.ok) {
        // Clear comment box
        setAdminReasons(prev => {
          const next = { ...prev };
          delete next[loanId];
          return next;
        });
        
        // Notify chat portal by adding system feedback
        const actionText = action === 'approve' ? 'APPROVED' : 'REJECTED';
        const systemAlert: Message = {
          sender: 'assistant',
          content: `⚡ **System Interrupt Resolved**\n\nSenior Risk Underwriter has **${actionText}** the loan application.\n\n*Comment:* ${reason}`,
          id: 'system_' + Date.now(),
          timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
        };
        setMessages(prev => [...prev, systemAlert]);
        fetchLoans();
      }
    } catch (err) {
      console.error("Error executing admin action:", err);
    }
  };

  // Compute stat aggregates
  const totalApplied = loans.length;
  const approvedCount = loans.filter(l => l.status === 'approved').length;
  const rejectedCount = loans.filter(l => l.status === 'rejected').length;
  const pendingCount = loans.filter(l => l.status === 'pending_human_approval').length;

  const pendingApprovals = loans.filter(l => l.status === 'pending_human_approval');

  // Determine stage active classes
  const isStageActive = (stageName: string) => agentState.stage === stageName;
  const isStageDone = (stageName: string) => {
    const order = ['collecting_info', 'checking_cibil', 'calculating_eligibility', 'awaiting_approval', 'finalized'];
    const currentIdx = order.indexOf(agentState.stage);
    const targetIdx = order.indexOf(stageName);
    return targetIdx < currentIdx;
  };

  return (
    <div className="dashboard-container">
      {/* Header */}
      <header className="dashboard-header">
        <div className="brand-section">
          <div className="brand-logo-container">
            <Bot className="brand-logo" />
          </div>
          <div className="brand-title">
            <h1>CreditGenius AI</h1>
            <p>LangGraph HITL Underwriting Desk</p>
          </div>
        </div>
        
        <div className="status-section">
          <div className="status-badge">
            <Sparkles size={12} className="text-purple-400" />
            <span>Agent: {process.env.NODE_ENV === 'development' ? 'Mock Engine' : 'Offline Safe'}</span>
          </div>
          <div className="status-badge">
            <div className="status-dot active"></div>
            <span>Backend Online</span>
          </div>
        </div>
      </header>

      {/* Main Grid */}
      <div className="dashboard-grid">
        
        {/* Left Column: Form & Graph Visualizer */}
        <aside className="panel-column left-column">
          {/* Stats Widget */}
          <div className="glass-panel">
            <div className="panel-title">
              <Users size={16} />
              <span>Portfolio Metrics</span>
            </div>
            <div className="stats-grid">
              <div className="stat-card">
                <span className="stat-label">Requested</span>
                <span className="stat-value">{totalApplied}</span>
              </div>
              <div className="stat-card">
                <span className="stat-label">Pending Review</span>
                <span className="stat-value" style={{ color: 'var(--warning-color)' }}>{pendingCount}</span>
              </div>
              <div className="stat-card">
                <span className="stat-label">Approved</span>
                <span className="stat-value" style={{ color: 'var(--success-color)' }}>{approvedCount}</span>
              </div>
              <div className="stat-card">
                <span className="stat-label">Rejected</span>
                <span className="stat-value" style={{ color: 'var(--danger-color)' }}>{rejectedCount}</span>
              </div>
            </div>
          </div>

          {/* Quick Sandbox */}
          <div className="glass-panel">
            <div className="panel-title">
              <FileText size={16} />
              <span>Sandbox Profiler</span>
            </div>
            <div className="loan-form">
              <div className="form-group">
                <label>Select Template Profile</label>
                <div className="form-input-wrapper">
                  <select 
                    className="form-input" 
                    style={{ paddingLeft: '0.75rem' }}
                    onChange={(e) => {
                      if (!e.target.value) return;
                      const [name, amount] = e.target.value.split(':');
                      handleQuickSubmit(name, parseFloat(amount));
                      e.target.value = '';
                    }}
                  >
                    <option value="">-- Click to Auto-Apply --</option>
                    <option value="sahil:650000">Sahil Kukreja (CIBIL: 780) - $650k (Auto)</option>
                    <option value="sahil:1200000">Sahil Kukreja (CIBIL: 780) - $1.2M (HITL)</option>
                    <option value="jane:500000">Jane Doe (CIBIL: 680) - $500k (Auto)</option>
                    <option value="john:450000">John Smith (CIBIL: 540) - $450k (Reject)</option>
                    <option value="alice:2500000">Alice Cooper (CIBIL: 820) - $2.5M (HITL)</option>
                  </select>
                </div>
              </div>
              
              <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)', marginTop: '0.25rem' }}>
                💡 Select a user to automatically simulate their entry values. High-value loans (&gt; $1,000,000) will pause execution awaiting admin approval.
              </div>
            </div>
          </div>

          {/* Timeline Visualizer */}
          <div className="glass-panel" style={{ flex: 1 }}>
            <div className="panel-title">
              <Activity size={16} />
              <span>Graph Execution State</span>
            </div>
            <div className="visualizer-container">
              
              {/* Step 1: Inputs */}
              <div className={`timeline-step ${isStageDone('collecting_info') ? 'completed' : isStageActive('collecting_info') ? 'active' : ''}`}>
                <div className="timeline-indicator">1</div>
                <div className="timeline-content">
                  <div className="timeline-label">Dialogue Collection</div>
                  <div className="timeline-meta">
                    {agentState.userId ? `ID: ${agentState.userId} | Amt: $${agentState.loanAmount.toLocaleString()}` : "Awaiting user parameters"}
                  </div>
                </div>
              </div>

              {/* Step 2: CIBIL */}
              <div className={`timeline-step ${isStageDone('checking_cibil') ? 'completed' : isStageActive('checking_cibil') ? 'active' : ''}`}>
                <div className="timeline-indicator">2</div>
                <div className="timeline-content">
                  <div className="timeline-label">CIBIL Database Lookup</div>
                  <div className="timeline-meta">
                    {agentState.cibilScore > 0 ? `Credit Score: ${agentState.cibilScore}` : "Pending database check"}
                  </div>
                </div>
              </div>

              {/* Step 3: Eligibility */}
              <div className={`timeline-step ${isStageDone('calculating_eligibility') ? 'completed' : isStageActive('calculating_eligibility') ? 'active' : ''}`}>
                <div className="timeline-indicator">3</div>
                <div className="timeline-content">
                  <div className="timeline-label">DTI Eligibility Engine</div>
                  <div className="timeline-meta">
                    {agentState.income > 0 ? `DTI Ratio computed` : "Pending financial analytics"}
                  </div>
                </div>
              </div>

              {/* Step 4: Human-in-the-loop */}
              <div className={`timeline-step ${
                agentState.status === 'pending_human_approval' ? 'active' : 
                (agentState.status === 'approved' || agentState.status === 'rejected') && agentState.loanAmount > 1000000 ? 'completed' : ''
              }`}>
                <div className="timeline-indicator">4</div>
                <div className="timeline-content">
                  <div className="timeline-label">Senior Risk Interlock</div>
                  <div className="timeline-meta">
                    {agentState.loanAmount > 1000000 
                      ? (agentState.status === 'pending_human_approval' ? "⚠️ HITL Paused (Blocked > $1M)" : "✅ Admin decision recorded")
                      : "Bypassed (Amount <= $1,000,000)"
                    }
                  </div>
                </div>
              </div>

              {/* Step 5: Final Decision */}
              <div className={`timeline-step ${agentState.stage === 'finalized' ? 'completed' : ''}`}>
                <div className="timeline-indicator">5</div>
                <div className="timeline-content">
                  <div className="timeline-label">Final Decision Dispatch</div>
                  <div className="timeline-meta">
                    {agentState.stage === 'finalized' ? `Status: ${agentState.status.toUpperCase()}` : "Awaiting workflow evaluation"}
                  </div>
                </div>
              </div>

            </div>
          </div>
        </aside>

        {/* Center Column: Interactive Chat Portal */}
        <main className="glass-panel chat-portal">
          <div className="panel-title">
            <Bot size={18} />
            <span>Conversational Agent Terminal</span>
          </div>

          <div className="chat-messages">
            {messages.map((msg) => (
              <div key={msg.id} className={`message-bubble ${msg.sender}`}>
                <div className="message-content">
                  {msg.content}
                </div>
                <span className="message-meta">
                  {msg.sender === 'assistant' ? 'AI Underwriter' : 'Customer'} • {msg.timestamp}
                </span>
              </div>
            ))}
            
            {isLoading && (
              <div className="tool-execution-badge">
                <Activity size={12} />
                <span>LangGraph is executing workflow nodes...</span>
              </div>
            )}
            <div ref={chatEndRef} />
          </div>

          <div className="chat-input-bar">
            <input
              type="text"
              placeholder="Ask a question or enter details (e.g. 'I am sahil and I need $1200000')"
              className="chat-input"
              value={inputMessage}
              onChange={(e) => setInputMessage(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && handleSendMessage()}
              disabled={isLoading}
            />
            <button 
              className="btn-send"
              onClick={() => handleSendMessage()}
              disabled={isLoading}
            >
              <Send size={16} />
            </button>
          </div>
        </main>

        {/* Right Column: Senior Admin Review Desk */}
        <section className="panel-column admin-panel-column">
          <div className="glass-panel admin-desk" style={{ height: '100%' }}>
            <div className="panel-title">
              <ShieldAlert size={16} />
              <span>Senior Underwriter Admin Desk</span>
            </div>
            
            {pendingApprovals.length === 0 ? (
              <div className="no-approvals">
                <Clock size={32} className="text-gray-500" />
                <p>No transactions awaiting risk approval.</p>
                <span style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>
                  Submit a loan request &gt; $1,000,000 to trigger a HITL interrupt.
                </span>
              </div>
            ) : (
              <div className="admin-desk-list">
                {pendingApprovals.map((loan) => (
                  <div key={loan.id} className="approval-card">
                    <div className="approval-header">
                      <div className="applicant-info">
                        <h4>{loan.user_name}</h4>
                        <p>ID: {loan.user_id}</p>
                      </div>
                      <span className="amount-badge">
                        ${loan.amount.toLocaleString()}
                      </span>
                    </div>

                    <div className="metrics-row">
                      <div className="metric-item">
                        <span className="metric-label">CIBIL</span>
                        <span className={`metric-value ${loan.cibil_score >= 750 ? 'excellent' : loan.cibil_score >= 650 ? 'warning' : 'danger'}`}>
                          {loan.cibil_score}
                        </span>
                      </div>
                      <div className="metric-item">
                        <span className="metric-label">Income</span>
                        <span className="metric-value">
                          ${(loan.income / 1000).toFixed(0)}k/mo
                        </span>
                      </div>
                      <div className="metric-item">
                        <span className="metric-label">Debts</span>
                        <span className="metric-value">
                          ${(loan.debts / 1000).toFixed(0)}k/mo
                        </span>
                      </div>
                    </div>

                    <div className="admin-decision-box">
                      <textarea
                        placeholder="Add decision comments / risk explanation..."
                        className="decision-reason-input"
                        value={adminReasons[loan.id] || ''}
                        onChange={(e) => setAdminReasons(prev => ({
                          ...prev,
                          [loan.id]: e.target.value
                        }))}
                      />
                      <div className="admin-actions">
                        <button 
                          className="btn-action approve"
                          onClick={() => handleAdminAction(loan.id, 'approve')}
                        >
                          <CheckCircle size={14} />
                          Approve
                        </button>
                        <button 
                          className="btn-action reject"
                          onClick={() => handleAdminAction(loan.id, 'reject')}
                        >
                          <XCircle size={14} />
                          Decline
                        </button>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </section>
        
      </div>
    </div>
  );
}

export default App;
