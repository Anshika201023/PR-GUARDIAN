
import { useEffect, useState } from "react";
import RepositoryReview from "./RepositoryReview";

import {
  ShieldCheck,
  Code2,
  LayoutDashboard,
  History,
  Settings,
  Play,
  AlertTriangle,
  CheckCircle2,
  Bug,
  ShieldAlert,
  Gauge,
  Loader2,
  Terminal,
  Sparkles,
  Trash2,
  RefreshCw,
  ArrowLeft,
  LogOut,
  Lock,
  Mail,
  GitBranch,
} from "lucide-react";

import "./App.css";

const API_URL = "http://127.0.0.1:8000";
const TOKEN_KEY = "pr_guardian_access_token";

const sampleCode = `import subprocess
import requests

password = "admin123"

user_input = input("Enter command: ")

eval(user_input)

subprocess.run(user_input, shell=True)

response = requests.get(
    "https://example.com",
    verify=False
)
`;

function App() {
  const [code, setCode] = useState(sampleCode);
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const [activePage, setActivePage] = useState("dashboard");
  const [history, setHistory] = useState([]);
  const [backendStatus, setBackendStatus] = useState("checking");

  // Authentication state
  const [user, setUser] = useState(null);
  const [token, setToken] = useState(
    () => localStorage.getItem(TOKEN_KEY) || ""
  );
  const [authLoading, setAuthLoading] = useState(true);
  const [authMode, setAuthMode] = useState("login");
  const [authEmail, setAuthEmail] = useState("");
  const [authPassword, setAuthPassword] = useState("");
  const [authError, setAuthError] = useState("");
  const [authBusy, setAuthBusy] = useState(false);

  // Check whether FastAPI is reachable.
  async function checkBackend() {
    setBackendStatus("checking");

    try {
      const response = await fetch(`${API_URL}/health`);

      if (!response.ok) {
        throw new Error("Backend health check failed.");
      }

      const data = await response.json();

      setBackendStatus(
        data.status === "healthy" ? "connected" : "disconnected"
      );
    } catch {
      setBackendStatus("disconnected");
    }
  }

  // Restore an existing login when the page is refreshed.
  useEffect(() => {
    async function initializeApp() {
      checkBackend();

      const savedToken = localStorage.getItem(TOKEN_KEY);

      if (!savedToken) {
        setAuthLoading(false);
        return;
      }

      try {
        const response = await fetch(`${API_URL}/auth/me`, {
          headers: {
            Authorization: `Bearer ${savedToken}`,
          },
        });

        if (!response.ok) {
          throw new Error("Your login session has expired.");
        }

        const account = await response.json();

        setToken(savedToken);
        setUser(account);
      } catch {
        localStorage.removeItem(TOKEN_KEY);
        setToken("");
        setUser(null);
      } finally {
        setAuthLoading(false);
      }
    }

    initializeApp();
  }, []);

  // Log out the current account.
  function handleLogout() {
    localStorage.removeItem(TOKEN_KEY);

    setToken("");
    setUser(null);
    setResult(null);
    setHistory([]);
    setError("");
    setAuthEmail("");
    setAuthPassword("");
    setAuthError("");
    setActivePage("dashboard");
    setCode(sampleCode);
  }

  // Load database-backed review history.
  useEffect(() => {
    if (!user || !token) {
      setHistory([]);
      return;
    }

    let cancelled = false;

    async function loadHistory() {
      try {
        const response = await fetch(
          `${API_URL}/reviews/history?limit=20&offset=0`,
          {
            headers: {
              Authorization: `Bearer ${token}`,
            },
          }
        );

        if (response.status === 401) {
          handleLogout();
          return;
        }

        const data = await response.json();

        if (!response.ok) {
          throw new Error(
            data.detail || "Could not load review history."
          );
        }

        if (!cancelled) {
          setHistory(data.reviews || []);
        }
      } catch (err) {
        console.error("Review history loading failed:", err);

        if (!cancelled) {
          setHistory([]);
        }
      }
    }

    loadHistory();

    return () => {
      cancelled = true;
    };
  }, [user, token]);

  // Handle registration and login.
  async function handleAuth(event) {
    event.preventDefault();

    setAuthError("");

    const email = authEmail.trim().toLowerCase();

    if (!email || !authPassword) {
      setAuthError("Please enter your email address and password.");
      return;
    }

    if (authMode === "register" && authPassword.length < 8) {
      setAuthError("Your password must contain at least 8 characters.");
      return;
    }

    setAuthBusy(true);

    try {
      if (authMode === "register") {
        const registerResponse = await fetch(
          `${API_URL}/auth/register`,
          {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
            },
            body: JSON.stringify({
              email,
              password: authPassword,
            }),
          }
        );

        const registerData = await registerResponse.json();

        if (!registerResponse.ok) {
          throw new Error(
            registerData.detail || "Account registration failed."
          );
        }
      }

      const loginResponse = await fetch(`${API_URL}/auth/login`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          email,
          password: authPassword,
        }),
      });

      const loginData = await loginResponse.json();

      if (!loginResponse.ok) {
        throw new Error(
          loginData.detail || "Login failed. Check your credentials."
        );
      }

      if (!loginData.access_token) {
        throw new Error("The backend did not return an access token.");
      }

      localStorage.setItem(TOKEN_KEY, loginData.access_token);

      setToken(loginData.access_token);
      setUser(loginData.user);

      setAuthPassword("");
      setAuthError("");
      setError("");
      setActivePage("dashboard");
      setBackendStatus("connected");
    } catch (err) {
      setAuthError(
        err.message.includes("Failed to fetch")
          ? "Cannot connect to the backend. Make sure FastAPI is running."
          : err.message
      );
    } finally {
      setAuthBusy(false);
    }
  }

  // Submit code to FastAPI.
  async function handleReview() {
    if (!code.trim()) {
      setError("Please enter some Python code to review.");
      return;
    }

    if (!token) {
      setError("Please log in before submitting a code review.");
      return;
    }

    setLoading(true);
    setError("");
    setResult(null);

    try {
      const response = await fetch(`${API_URL}/review`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({ code }),
      });

      const data = await response.json();

      if (response.status === 401) {
        handleLogout();
        throw new Error(
          "Your login session expired. Please log in again."
        );
      }

      if (!response.ok) {
        throw new Error(
          data.detail || "The review request failed."
        );
      }

      if (!data.review) {
        throw new Error(
          "The backend returned an unexpected response."
        );
      }

      setResult(data.review);

      // Refresh review history.
      const historyResponse = await fetch(
        `${API_URL}/reviews/history?limit=20&offset=0`,
        {
          headers: {
            Authorization: `Bearer ${token}`,
          },
        }
      );

      if (historyResponse.status === 401) {
        handleLogout();
        throw new Error(
          "Your login session expired. Please log in again."
        );
      }

      if (historyResponse.ok) {
        const historyData = await historyResponse.json();
        setHistory(historyData.reviews || []);
      }

      setBackendStatus("connected");
    } catch (err) {
      setError(
        err.message.includes("Failed to fetch")
          ? "Cannot connect to the backend. Check that FastAPI is running and CORS is configured."
          : err.message
      );

      if (err.message.includes("Cannot connect")) {
        setBackendStatus("disconnected");
      }
    } finally {
      setLoading(false);
    }
  }

  // Open a saved review.
  async function openHistoryItem(item) {
    if (!token) {
      setError("Please log in to open a saved review.");
      return;
    }

    setLoading(true);
    setError("");

    try {
      const response = await fetch(
        `${API_URL}/reviews/${item.id}`,
        {
          headers: {
            Authorization: `Bearer ${token}`,
          },
        }
      );

      const data = await response.json();

      if (response.status === 401) {
        handleLogout();
        throw new Error(
          "Your login session expired. Please log in again."
        );
      }

      if (!response.ok) {
        throw new Error(
          data.detail || "Could not load the saved review."
        );
      }

      setCode(data.code || "");
      setResult(data.review || null);
      setActivePage("dashboard");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  function clearEditor() {
    setCode("");
    setResult(null);
    setError("");
  }

  function loadSample() {
    setCode(sampleCode);
    setResult(null);
    setError("");
  }

  const score = result?.quality_score ?? 0;
  const findings = result?.findings ?? [];

  const highPriorityCount = findings.filter((item) =>
    ["high", "critical"].includes(
      (item.severity || "").toLowerCase()
    )
  ).length;

  function getSeverityClass(severity) {
    return (severity || "info").toLowerCase();
  }

  function getSeverityIcon(severity) {
    const value = (severity || "").toLowerCase();

    if (value === "critical" || value === "high") {
      return <ShieldAlert size={17} />;
    }

    if (value === "medium") {
      return <AlertTriangle size={17} />;
    }

    return <Bug size={17} />;
  }

  function renderFinding(finding, index) {
    return (
      <article
        className="finding-card"
        key={`${finding.title}-${finding.line_number}-${index}`}
      >
        <div
          className={`finding-icon ${getSeverityClass(
            finding.severity
          )}`}
        >
          {getSeverityIcon(finding.severity)}
        </div>

        <div className="finding-details">
          <div className="finding-title-row">
            <h4>{finding.title}</h4>

            <span
              className={`severity ${getSeverityClass(
                finding.severity
              )}`}
            >
              {finding.severity || "Info"}
            </span>
          </div>

          <p>{finding.explanation}</p>

          <div className="finding-meta">
            <span>{finding.category || "General"}</span>
            <span>Line {finding.line_number ?? "N/A"}</span>
          </div>

          {finding.suggestion && (
            <div className="suggestion">
              <strong>Suggestion:</strong> {finding.suggestion}
            </div>
          )}
        </div>
      </article>
    );
  }

  // Loading screen.
  if (authLoading) {
    return (
      <div className="auth-loading">
        <Loader2 className="spin" size={34} />
        <p>Connecting to PR Guardian...</p>
      </div>
    );
  }

  // Login/register screen.
  if (!user) {
    return (
      <div className="auth-page">
        <div className="auth-card">
          <div className="auth-brand-icon">
            <ShieldCheck size={30} />
          </div>

          <h1>PR Guardian</h1>

          <p className="auth-subtitle">
            AI-powered code review for safer software.
          </p>

          <div className="auth-tabs">
            <button
              type="button"
              className={authMode === "login" ? "selected" : ""}
              onClick={() => {
                setAuthMode("login");
                setAuthError("");
              }}
            >
              Log in
            </button>

            <button
              type="button"
              className={authMode === "register" ? "selected" : ""}
              onClick={() => {
                setAuthMode("register");
                setAuthError("");
              }}
            >
              Create account
            </button>
          </div>

          <form onSubmit={handleAuth} className="auth-form">
            <label htmlFor="auth-email">Email address</label>

            <div className="auth-input-wrap">
              <Mail size={17} />

              <input
                id="auth-email"
                type="email"
                value={authEmail}
                onChange={(event) => setAuthEmail(event.target.value)}
                placeholder="you@example.com"
                autoComplete="email"
                required
              />
            </div>

            <label htmlFor="auth-password">Password</label>

            <div className="auth-input-wrap">
              <Lock size={17} />

              <input
                id="auth-password"
                type="password"
                value={authPassword}
                onChange={(event) =>
                  setAuthPassword(event.target.value)
                }
                placeholder={
                  authMode === "register"
                    ? "At least 8 characters"
                    : "Enter your password"
                }
                autoComplete={
                  authMode === "register"
                    ? "new-password"
                    : "current-password"
                }
                minLength={authMode === "register" ? 8 : 1}
                required
              />
            </div>

            {authError && (
              <div className="auth-error">
                <AlertTriangle size={16} />
                {authError}
              </div>
            )}

            <button
              type="submit"
              className="auth-submit"
              disabled={authBusy}
            >
              {authBusy ? (
                <>
                  <Loader2 className="spin" size={17} />
                  Please wait...
                </>
              ) : authMode === "register" ? (
                "Create account"
              ) : (
                "Log in"
              )}
            </button>
          </form>

          <p className="auth-footer">
            Your code reviews are processed by your local PR Guardian
            backend.
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="app-shell">
      {/* SIDEBAR */}
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-icon">
            <ShieldCheck size={25} />
          </div>

          <div>
            <h2>PR Guardian</h2>
            <span>AI CODE REVIEW</span>
          </div>
        </div>

        <div className="sidebar-label">WORKSPACE</div>

        <nav className="navigation">
          <button
            className={`nav-item ${
              activePage === "dashboard" ? "active" : ""
            }`}
            onClick={() => setActivePage("dashboard")}
          >
            <LayoutDashboard size={18} />
            Dashboard
          </button>

          {/* GITHUB REPOSITORY REVIEW */}
          <button
            className={`nav-item ${
              activePage === "repositories" ? "active" : ""
            }`}
            onClick={() => setActivePage("repositories")}
          >
            <GitBranch size={18} />
            <span>Repository Review</span>
          </button>

          <button
            className={`nav-item ${
              activePage === "history" ? "active" : ""
            }`}
            onClick={() => setActivePage("history")}
          >
            <History size={18} />
            Review History
            <span className="coming-soon">{history.length}</span>
          </button>

          <button
            className={`nav-item ${
              activePage === "settings" ? "active" : ""
            }`}
            onClick={() => setActivePage("settings")}
          >
            <Settings size={18} />
            Settings
          </button>
        </nav>

        <div className="sidebar-bottom">
          <div className="backend-card">
            <div className="backend-heading">
              <span
                className={`status-dot ${
                  backendStatus === "connected" ? "green-dot" : ""
                }`}
              />

              Backend{" "}
              {backendStatus === "connected"
                ? "connected"
                : backendStatus === "checking"
                ? "checking..."
                : "disconnected"}
            </div>

            <p>API: 127.0.0.1:8000</p>

            <span className="backend-caption">
              {backendStatus === "connected"
                ? "FastAPI is responding"
                : "Check that FastAPI is running"}
            </span>
          </div>

          <div className="sidebar-footer">
            <Code2 size={17} />
            <span>PR Guardian · v1.2.0</span>
          </div>
        </div>
      </aside>

      {/* MAIN CONTENT */}
      <main className="main-content">
        <header className="topbar">
          <div className="breadcrumb">
            Workspace <span>/</span>{" "}
            <strong>
              {activePage === "dashboard"
                ? "Dashboard"
                : activePage === "history"
                ? "Review History"
                : activePage === "repositories"
                ? "Repository Review"
                : "Settings"}
            </strong>
          </div>

          <div className="topbar-right">
            <span className="local-badge">
              <span className="status-dot green-dot" />
              LOCAL AI ENGINE
            </span>

            <div className="account-menu">
              <div className="avatar">
                {user.email?.charAt(0).toUpperCase() || "PG"}
              </div>

              <span className="account-email">{user.email}</span>

              <button
                className="logout-button"
                onClick={handleLogout}
                type="button"
                title="Log out"
              >
                <LogOut size={16} />
                Log out
              </button>
            </div>
          </div>
        </header>

        <section className="page-content">
          {/* DASHBOARD PAGE */}
          {activePage === "dashboard" && (
            <>
              <div className="welcome-section">
                <div className="eyebrow">
                  <Sparkles size={14} />
                  INTELLIGENT CODE ANALYSIS
                </div>

                <h1>Code Review Dashboard</h1>

                <p>
                  Find bugs, detect security risks, and improve
                  code quality with AI-powered reviews.
                </p>
              </div>

              {/* STATISTICS */}
              <div className="stats-grid">
                <div className="stat-card">
                  <div className="stat-icon purple">
                    <Gauge size={20} />
                  </div>

                  <div className="stat-info">
                    <span>Code Quality Score</span>
                    <strong>
                      {result ? `${score}/100` : "--"}
                    </strong>
                    <small>
                      {result ? "Latest review" : "Awaiting review"}
                    </small>
                  </div>
                </div>

                <div className="stat-card">
                  <div className="stat-icon red">
                    <ShieldAlert size={20} />
                  </div>

                  <div className="stat-info">
                    <span>Total Findings</span>
                    <strong>
                      {result ? findings.length : "--"}
                    </strong>
                    <small>Issues detected</small>
                  </div>
                </div>

                <div className="stat-card">
                  <div className="stat-icon orange">
                    <AlertTriangle size={20} />
                  </div>

                  <div className="stat-info">
                    <span>High / Critical</span>
                    <strong>
                      {result ? highPriorityCount : "--"}
                    </strong>
                    <small>Priority findings</small>
                  </div>
                </div>

                <div className="stat-card">
                  <div className="stat-icon green">
                    <CheckCircle2 size={20} />
                  </div>

                  <div className="stat-info">
                    <span>AI Engine</span>
                    <strong className="engine-status">
                      {result
                        ? result.analysis_engine?.ai_available
                          ? "Ready"
                          : "Static only"
                        : "Local"}
                    </strong>
                    <small>Ollama · Qwen</small>
                  </div>
                </div>
              </div>

              {/* EDITOR AND RESULTS */}
              <div className="workspace-grid">
                <section className="panel editor-panel">
                  <div className="panel-header">
                    <div className="panel-title">
                      <Code2 size={19} />

                      <div>
                        <h2>Code Input</h2>
                        <p>Paste your Python code below</p>
                      </div>
                    </div>

                    <span className="file-type">PYTHON</span>
                  </div>

                  <div className="editor-toolbar">
                    <div className="file-tab">
                      <Code2 size={15} />
                      review.py
                    </div>

                    <span>{code.split("\n").length} lines</span>
                  </div>

                  <div className="code-editor">
                    <div className="line-numbers">
                      {code.split("\n").map((_, index) => (
                        <div key={index}>{index + 1}</div>
                      ))}
                    </div>

                    <textarea
                      value={code}
                      onChange={(event) => setCode(event.target.value)}
                      spellCheck="false"
                      aria-label="Python code to review"
                      placeholder="Paste your Python code here..."
                    />
                  </div>

                  <div className="editor-footer">
                    <span>
                      <span className="status-dot green-dot" />
                      Python · AST + AI Analysis
                    </span>

                    <span>
                      {code.length.toLocaleString()} characters
                    </span>
                  </div>

                  {error && (
                    <div className="error-message">
                      <AlertTriangle size={17} />
                      {error}
                    </div>
                  )}

                  <div className="editor-actions">
                    <button
                      className="secondary-button"
                      onClick={loadSample}
                      type="button"
                    >
                      <RefreshCw size={15} />
                      Load Sample
                    </button>

                    <button
                      className="secondary-button"
                      onClick={clearEditor}
                      type="button"
                    >
                      <Trash2 size={15} />
                      Clear
                    </button>
                  </div>

                  <button
                    className="review-button"
                    onClick={handleReview}
                    disabled={loading || !code.trim()}
                    type="button"
                  >
                    {loading ? (
                      <>
                        <Loader2 className="spin" size={18} />
                        Reviewing code...
                      </>
                    ) : (
                      <>
                        <Play size={17} fill="currentColor" />
                        Review Code
                      </>
                    )}
                  </button>

                  <p className="editor-note">
                    <ShieldCheck size={14} />
                    Your code is analyzed by your PR Guardian backend.
                  </p>
                </section>

                {/* RESULTS PANEL */}
                <section className="panel results-panel">
                  <div className="panel-header">
                    <div className="panel-title">
                      <Terminal size={19} />

                      <div>
                        <h2>Review Results</h2>
                        <p>Analysis and recommendations</p>
                      </div>
                    </div>

                    {result && (
                      <span className="result-badge">
                        COMPLETED
                      </span>
                    )}
                  </div>

                  {!result && !loading && (
                    <div className="empty-state">
                      <div className="empty-icon">
                        <Code2 size={27} />
                      </div>

                      <h3>Ready to review</h3>

                      <p>
                        Submit your code to see security findings,
                        bugs, and AI-powered recommendations here.
                      </p>

                      <div className="empty-features">
                        <span>
                          <ShieldCheck size={15} />
                          Security analysis
                        </span>

                        <span>
                          <Bug size={15} />
                          Bug detection
                        </span>

                        <span>
                          <Gauge size={15} />
                          Quality scoring
                        </span>
                      </div>
                    </div>
                  )}

                  {loading && (
                    <div className="loading-state">
                      <Loader2 className="spin" size={34} />
                      <h3>Analyzing your code</h3>
                      <p>
                        Static analysis and AI review are running...
                      </p>
                    </div>
                  )}

                  {result && !loading && (
                    <div className="results-content">
                      <div className="score-section">
                        <div
                          className="score-circle"
                          style={{
                            "--score-angle": `${score * 3.6}deg`,
                          }}
                        >
                          <div className="score-inner">
                            <strong>{score}</strong>
                            <span>/ 100</span>
                          </div>
                        </div>

                        <div className="score-description">
                          <h3>
                            {result.summary || "Review completed"}
                          </h3>

                          <p>Overall code quality score</p>

                          <span className="score-caption">
                            {score >= 85
                              ? "Great work! Your code looks healthy."
                              : score >= 60
                              ? "Some improvements are recommended."
                              : "Important issues need your attention."}
                          </span>
                        </div>
                      </div>

                      <div className="findings-heading">
                        <h3>Detected Findings</h3>
                        <span>{findings.length} issues</span>
                      </div>

                      {findings.length === 0 ? (
                        <div className="clean-result">
                          <CheckCircle2 size={23} />

                          <div>
                            <strong>No issues detected</strong>
                            <p>
                              Your code passed the available checks.
                            </p>
                          </div>
                        </div>
                      ) : (
                        <div className="findings-list">
                          {findings.map(renderFinding)}
                        </div>
                      )}

                      <div className="engine-footer">
                        <ShieldCheck size={15} />
                        Static analysis
                        {result.analysis_engine?.ai_available
                          ? " + AI review"
                          : " · AI unavailable"}
                      </div>
                    </div>
                  )}
                </section>
              </div>
            </>
          )}

          {/* GITHUB REPOSITORY REVIEW PAGE */}
          {activePage === "repositories" && (
            <RepositoryReview token={token} />
          )}

          {/* REVIEW HISTORY PAGE */}
          {activePage === "history" && (
            <section className="panel standalone-panel">
              <div className="panel-header">
                <div className="panel-title">
                  <History size={19} />

                  <div>
                    <h2>Review History</h2>
                    <p>
                      Your saved reviews from the PR Guardian database
                    </p>
                  </div>
                </div>

                <span className="file-type">
                  {history.length} REVIEWS
                </span>
              </div>

              {history.length === 0 ? (
                <div className="empty-state">
                  <History size={35} />
                  <h3>No reviews yet</h3>

                  <p>
                    Your completed code reviews will appear here.
                  </p>

                  <button
                    className="review-button history-action"
                    onClick={() => setActivePage("dashboard")}
                  >
                    Go to Dashboard
                  </button>
                </div>
              ) : (
                <div className="history-list">
                  {history.map((item) => (
                    <button
                      className="history-item"
                      key={item.id}
                      onClick={() => openHistoryItem(item)}
                      disabled={loading}
                    >
                      <div>
                        <strong>
                          Code review · Score{" "}
                          {item.quality_score ?? 0}/100
                        </strong>

                        <span>
                          {item.created_at
                            ? new Date(item.created_at).toLocaleString()
                            : "Date unavailable"}
                        </span>

                        <small>
                          {item.findings_count ?? 0} findings
                        </small>

                        {item.summary && (
                          <small>{item.summary}</small>
                        )}
                      </div>

                      <ArrowLeft
                        className="history-arrow"
                        size={18}
                      />
                    </button>
                  ))}
                </div>
              )}
            </section>
          )}

          {/* SETTINGS PAGE */}
          {activePage === "settings" && (
            <section className="panel standalone-panel">
              <div className="panel-header">
                <div className="panel-title">
                  <Settings size={19} />

                  <div>
                    <h2>Settings</h2>
                    <p>PR Guardian configuration</p>
                  </div>
                </div>
              </div>

              <div className="settings-content">
                <div className="setting-row">
                  <div>
                    <strong>Signed-in account</strong>
                    <p>{user.email}</p>
                  </div>

                  <span className="connection-label online">
                    Logged in
                  </span>
                </div>

                <div className="setting-row">
                  <div>
                    <strong>Backend API</strong>
                    <p>{API_URL}</p>
                  </div>

                  <span
                    className={`connection-label ${
                      backendStatus === "connected" ? "online" : ""
                    }`}
                  >
                    {backendStatus === "connected"
                      ? "Connected"
                      : backendStatus === "checking"
                      ? "Checking"
                      : "Disconnected"}
                  </span>
                </div>

                <div className="setting-row">
                  <div>
                    <strong>AI Model</strong>
                    <p>Ollama · Qwen 2.5 Coder 7B</p>
                  </div>

                  <span className="connection-label online">
                    Local
                  </span>
                </div>

                <div className="setting-row">
                  <div>
                    <strong>Analysis Engine</strong>
                    <p>
                      Python AST static analysis + AI review
                    </p>
                  </div>
                </div>

                <button
                  className="review-button settings-check"
                  onClick={checkBackend}
                  type="button"
                >
                  <RefreshCw size={16} />
                  Check Backend Connection
                </button>

                <button
                  className="secondary-button settings-logout"
                  onClick={handleLogout}
                  type="button"
                >
                  <LogOut size={16} />
                  Log out
                </button>
              </div>
            </section>
          )}
        </section>
      </main>
    </div>
  );
}

export default App;
