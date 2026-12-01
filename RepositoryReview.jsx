import { useEffect, useMemo, useState } from "react";
import {
  RefreshCw,
  GitBranch,
  Play,
  Loader2,
  ShieldCheck,
  ShieldAlert,
  AlertTriangle,
  CheckCircle2,
  ExternalLink,
  FileCode2,
  ChevronDown,
  ChevronRight,
  Unplug,
  Download,
  Upload,
  Save,
  Plus,
  Search,
  Code2,
} from "lucide-react";
import "./RepositoryReview.css";

const API_URL = "http://127.0.0.1:8000";

function RepositoryReview({ token }) {
  const [githubStatus, setGithubStatus] = useState(null);
  const [repositories, setRepositories] = useState([]);
  const [branches, setBranches] = useState([]);
  const [selectedRepository, setSelectedRepository] = useState("");
  const [selectedBranch, setSelectedBranch] = useState("");

  const [pullData, setPullData] = useState(null);
  const [pulledFiles, setPulledFiles] = useState([]);
  const [selectedFile, setSelectedFile] = useState("");
  const [fileSearch, setFileSearch] = useState("");
  const [newFilePath, setNewFilePath] = useState("");
  const [creatingFile, setCreatingFile] = useState(false);

  const [pushTarget, setPushTarget] = useState("existing");
  const [targetBranch, setTargetBranch] = useState("main");
  const [newBranch, setNewBranch] = useState("");
  const [commitMessage, setCommitMessage] = useState("Add or update reviewed file");
  const [pushResult, setPushResult] = useState(null);
  const [pendingPush, setPendingPush] = useState(null);
  const [reviewData, setReviewData] = useState(null);

  const [loadingStatus, setLoadingStatus] = useState(true);
  const [loadingRepositories, setLoadingRepositories] = useState(false);
  const [loadingBranches, setLoadingBranches] = useState(false);
  const [pullLoading, setPullLoading] = useState(false);
  const [reviewLoading, setReviewLoading] = useState(false);
  const [fileReviewLoading, setFileReviewLoading] = useState(false);
  const [pushLoading, setPushLoading] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [severityFilter, setSeverityFilter] = useState("all");
  const [categoryFilter, setCategoryFilter] = useState("all");
  const [expandedFiles, setExpandedFiles] = useState({});

  const authHeaders = { Authorization: `Bearer ${token}` };

  async function apiRequest(url, options = {}) {
    const response = await fetch(`${API_URL}${url}`, {
      ...options,
      headers: { ...authHeaders, ...(options.headers || {}) },
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(data.detail || data.message || `Request failed (${response.status})`);
    }
    return data;
  }

  function clearRepositoryData() {
    setPullData(null);
    setPulledFiles([]);
    setSelectedFile("");
    setReviewData(null);
    setPushResult(null);
    setPendingPush(null);
    setNewFilePath("");
    setCreatingFile(false);
    setExpandedFiles({});
  }

  async function loadGitHubStatus() {
    setLoadingStatus(true);
    setError("");
    try {
      const data = await apiRequest("/github/status");
      setGithubStatus(data);
      if (data.connected) await loadRepositories();
    } catch (err) {
      setError(err.message);
      setGithubStatus({ connected: false });
    } finally {
      setLoadingStatus(false);
    }
  }

  async function connectGitHub() {
    setError("");
    try {
      const data = await apiRequest("/github/connect");
      if (!data.authorization_url) throw new Error("GitHub authorization URL was not returned.");
      window.location.href = data.authorization_url;
    } catch (err) {
      setError(err.message);
    }
  }

  async function disconnectGitHub() {
    if (!window.confirm("Are you sure you want to disconnect your GitHub account?")) return;
    setError("");
    setSuccess("");
    try {
      await apiRequest("/github/disconnect", { method: "DELETE" });
      setGithubStatus({ connected: false });
      setRepositories([]);
      setBranches([]);
      setSelectedRepository("");
      setSelectedBranch("");
      clearRepositoryData();
    } catch (err) {
      setError(err.message);
    }
  }

  async function loadRepositories() {
    setLoadingRepositories(true);
    setError("");
    try {
      const data = await apiRequest("/github/repositories?page=1&per_page=100");
      setRepositories(data.repositories || []);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoadingRepositories(false);
    }
  }

  async function loadBranches(repositoryFullName) {
    if (!repositoryFullName) {
      setBranches([]);
      setSelectedBranch("");
      return;
    }
    const [owner, repo] = repositoryFullName.split("/");
    setLoadingBranches(true);
    setBranches([]);
    setSelectedBranch("");
    try {
      const data = await apiRequest(
        `/github/repositories/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}/branches?page=1&per_page=100`
      );
      const list = data.branches || [];
      setBranches(list);
      const defaultBranch = repositories.find((item) => item.full_name === repositoryFullName)?.default_branch;
      const preferred = list.find((branch) => branch.name === defaultBranch) || list[0];
      if (preferred) {
        setSelectedBranch(preferred.name);
        setTargetBranch(preferred.name);
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setLoadingBranches(false);
    }
  }

  async function pullRepository() {
    if (!selectedRepository || !selectedBranch) {
      setError("Select a repository and branch before pulling.");
      return;
    }
    const [owner, repo] = selectedRepository.split("/");
    setPullLoading(true);
    setError("");
    setSuccess("");
    clearRepositoryData();
    try {
      const data = await apiRequest(
        `/github/repositories/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}/pull?branch=${encodeURIComponent(selectedBranch)}`
      );
      const files = (data.files || []).map((file) => ({
        path: file.path,
        content: file.content ?? "",
        size: file.size ?? 0,
        isNew: false,
        dirty: false,
      }));
      setPullData(data);
      setPulledFiles(files);
      if (files.length) setSelectedFile(files[0].path);
      setSuccess(`Pulled ${files.length} file(s) from ${selectedRepository} (${selectedBranch}).`);
    } catch (err) {
      setError(err.message);
    } finally {
      setPullLoading(false);
    }
  }

  function updateCurrentFile(content) {
    if (!selectedFile) return;
    setPulledFiles((previous) => previous.map((file) =>
      file.path === selectedFile ? { ...file, content, dirty: true } : file
    ));
    setReviewData(null);
    setPushResult(null);
    setPendingPush(null);
  }

  function addNewFile() {
    const path = newFilePath.trim().replace(/\\/g, "/");
    if (!path) {
      setError("Enter a path for the new file, for example src/example.py.");
      return;
    }
    if (path.startsWith("/") || path.split("/").some((part) => !part || part === "." || part === "..")) {
      setError("Enter a valid relative file path. Do not use empty, '.' or '..' path segments.");
      return;
    }
    if (pulledFiles.some((file) => file.path === path)) {
      setError("A file with that path is already in the pulled repository.");
      return;
    }
    setPulledFiles((previous) => [...previous, { path, content: "", size: 0, isNew: true, dirty: true }]);
    setSelectedFile(path);
    setNewFilePath("");
    setCreatingFile(false);
    setPendingPush(null);
    setReviewData(null);
    setError("");
    setSuccess(`New file ${path} added to the editor. It has not been pushed yet.`);
  }

  async function startReview() {
    if (!selectedRepository || !selectedBranch) {
      setError("Please select a repository and branch first.");
      return;
    }
    const [owner, repo] = selectedRepository.split("/");
    setReviewLoading(true);
    setError("");
    setSuccess("");
    setReviewData(null);
    setPendingPush(null);
    setPushResult(null);
    setExpandedFiles({});
    try {
      // This existing endpoint reviews the selected repository branch.
      const data = await apiRequest(
        `/github/repositories/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}/review`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ branch: selectedBranch }),
        }
      );
      setReviewData(data);
      setSuccess("Repository review completed.");
    } catch (err) {
      setError(err.message);
    } finally {
      setReviewLoading(false);
    }
  }

  async function pushReviewedFile(fileToPush, overrideWarning = false) {
    if (!fileToPush?.path || typeof fileToPush.content !== "string") {
      setError("There is no reviewed file ready to push. Review the selected file again.");
      return;
    }
    const [owner, repo] = selectedRepository.split("/");
    const destination = pushTarget === "existing" ? targetBranch : newBranch.trim();
    const payload = {
      target: pushTarget,
      base_branch: pushTarget === "existing" ? destination : selectedBranch,
      commit_message: commitMessage.trim(),
      file: { path: fileToPush.path, content: fileToPush.content },
    };
    if (pushTarget === "new") payload.new_branch = newBranch.trim();

    setPushLoading(true);
    setError("");
    setSuccess(overrideWarning
      ? `User approved pushing ${fileToPush.path} despite the review suggestions...`
      : `Review passed for ${fileToPush.path}. Pushing one file...`);
    try {
      const data = await apiRequest(
        `/github/repositories/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}/push`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        }
      );
      setPushResult(data);
      setPendingPush(null);
      setSuccess(`${fileToPush.path} was pushed successfully. ${data.message || ""}`);
      setPulledFiles((previous) => previous.map((item) =>
        item.path === fileToPush.path ? { ...item, dirty: false, isNew: false } : item
      ));
    } catch (err) {
      setError(err.message);
    } finally {
      setPushLoading(false);
    }
  }

  async function pushChanges() {
    if (!selectedRepository || !selectedBranch) {
      setError("Select a repository and base branch first.");
      return;
    }
    const file = pulledFiles.find((item) => item.path === selectedFile);
    if (!file) {
      setError("Select or create one file before pushing.");
      return;
    }
    if (!file.content.trim() && !window.confirm("The selected file is empty. Review and push it anyway?")) return;
    if (!commitMessage.trim()) {
      setError("Enter a commit message.");
      return;
    }
    if (pushTarget === "existing" && !targetBranch.trim()) {
      setError("Select a destination branch.");
      return;
    }
    if (pushTarget === "new" && !newBranch.trim()) {
      setError("Enter a name for the new branch.");
      return;
    }

    const [owner, repo] = selectedRepository.split("/");
    setPushLoading(true);
    setFileReviewLoading(true);
    setError("");
    setSuccess("");
    setPushResult(null);
    setPendingPush(null);
    setReviewData(null);
    setExpandedFiles({ [file.path]: true });
    try {
      // Review only the current editor content. This is deliberately NOT
      // the repository-wide /review endpoint.
      const fileReview = await apiRequest(
        `/github/repositories/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}/review-file`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ branch: selectedBranch, path: file.path, content: file.content }),
        }
      );
      setReviewData(fileReview);

      if (!fileReview.review?.review_complete) {
        setError("The file review is incomplete, so PR Guardian has not pushed it. Resolve the review coverage problem and try again.");
        return;
      }

      const rawScore = fileReview.review?.quality_score;
      const score = rawScore == null || rawScore === "" ? null : Number(rawScore);
      const hasPerfectScore = score !== null && Number.isFinite(score) && score >= 100;
      if (!hasPerfectScore) {
        // Keep the exact reviewed content so the user explicitly chooses
        // whether to edit/re-review or override and push this same version.
        setPendingPush({ path: file.path, content: file.content, score: Number.isFinite(score) ? score : null });
        setSuccess(`File review finished${Number.isFinite(score) ? ` with a score of ${score}/100` : " but no score was returned"}. Nothing has been pushed. Review the findings, edit and retry, or choose Push anyway.`);
        return;
      }

      await pushReviewedFile(file, false);
    } catch (err) {
      setError(err.message);
    } finally {
      setFileReviewLoading(false);
      setPushLoading(false);
    }
  }

  async function pushAnyway() {
    if (!pendingPush) return;
    const file = pulledFiles.find((item) => item.path === pendingPush.path);
    if (!file || file.content !== pendingPush.content) {
      setError("The file has changed since it was reviewed. Run the file review again before pushing.");
      setPendingPush(null);
      return;
    }
    const scoreLabel = pendingPush.score == null ? "an unavailable score" : `${pendingPush.score}/100`;
    if (!window.confirm(`The selected file scored ${scoreLabel}. Push it anyway despite the review suggestions?`)) return;
    await pushReviewedFile(pendingPush, true);
  }

  useEffect(() => {
    if (token) loadGitHubStatus();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token]);

  useEffect(() => {
    if (selectedRepository) loadBranches(selectedRepository);
    else {
      setBranches([]);
      setSelectedBranch("");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedRepository]);

  const currentFile = pulledFiles.find((file) => file.path === selectedFile);
  const visibleFiles = useMemo(() => {
    const query = fileSearch.trim().toLowerCase();
    return query ? pulledFiles.filter((file) => file.path.toLowerCase().includes(query)) : pulledFiles;
  }, [pulledFiles, fileSearch]);

  const review = reviewData?.review;
  const findings = review?.findings || [];
  const filteredFindings = useMemo(() => findings.filter((finding) => {
    const severityMatches = severityFilter === "all" || (finding.severity || "").toLowerCase() === severityFilter;
    const categoryMatches = categoryFilter === "all" || (finding.category || "").toLowerCase() === categoryFilter;
    return severityMatches && categoryMatches;
  }), [findings, severityFilter, categoryFilter]);
  const groupedFindings = useMemo(() => filteredFindings.reduce((groups, finding) => {
    const path = finding.file_path || "Unknown file";
    if (!groups[path]) groups[path] = [];
    groups[path].push(finding);
    return groups;
  }, {}), [filteredFindings]);
  const severityCounts = useMemo(() => findings.reduce((counts, finding) => {
    const severity = (finding.severity || "info").toLowerCase();
    counts[severity] = (counts[severity] || 0) + 1;
    return counts;
  }, { critical: 0, high: 0, medium: 0, low: 0, info: 0 }), [findings]);
  const categories = useMemo(() => [...new Set(findings.map((item) => (item.category || "").toLowerCase()).filter(Boolean))], [findings]);

  function toggleFile(path) {
    setExpandedFiles((previous) => ({ ...previous, [path]: !(previous[path] ?? true) }));
  }
  function getSeverityClass(severity) {
    return (severity || "info").toLowerCase();
  }

  if (loadingStatus) {
    return <div className="repo-loading"><Loader2 className="spin" size={28} /><p>Checking GitHub connection...</p></div>;
  }

  return (
    <div className="repo-review-page">
      <div className="repo-page-heading">
        <div>
          <div className="repo-eyebrow">SOURCE CONTROL</div>
          <h1>GitHub Repository Review</h1>
          <p>Pull repository files, create or edit one file, review your repository, and push only the selected file.</p>
        </div>
        <div className="repo-heading-icon"><GitBranch size={30} /></div>
      </div>

      {error && <div className="repo-error"><AlertTriangle size={18} /><span>{error}</span><button onClick={() => setError("")}>Dismiss</button></div>}
      {success && <div className="repo-success"><CheckCircle2 size={18} /><span>{success}</span><button onClick={() => setSuccess("")}>Dismiss</button></div>}

      <section className="repo-connection-card">
        <div className="repo-connection-left">
          <div className="repo-github-icon"><GitBranch size={25} /></div>
          <div>
            <h3>GitHub Connection</h3>
            {githubStatus?.connected ? <p>Connected as <strong>@{githubStatus.github_username}</strong></p> : <p>Connect your GitHub account to access your repositories.</p>}
          </div>
        </div>
        {githubStatus?.connected ? (
          <div className="repo-connection-actions">
            <span className="repo-connected-label"><CheckCircle2 size={15} />Connected</span>
            <button className="repo-disconnect-button" onClick={disconnectGitHub}><Unplug size={15} />Disconnect</button>
          </div>
        ) : <button className="repo-primary-button" onClick={connectGitHub}><GitBranch size={17} />Connect GitHub</button>}
      </section>

      {githubStatus?.connected && <>
        <section className="repo-selection-card">
          <div className="repo-section-heading">
            <div><h2>Select Repository</h2><p>Choose a repository and branch to pull or review.</p></div>
            <button className="repo-icon-button" onClick={loadRepositories} disabled={loadingRepositories} title="Refresh repositories"><RefreshCw size={17} className={loadingRepositories ? "spin" : ""} /></button>
          </div>
          <div className="repo-select-grid">
            <label><span>Repository</span>
              <select value={selectedRepository} onChange={(event) => { setSelectedRepository(event.target.value); clearRepositoryData(); }} disabled={loadingRepositories}>
                <option value="">{loadingRepositories ? "Loading repositories..." : "Select a repository"}</option>
                {repositories.map((repository) => <option key={repository.id} value={repository.full_name}>{repository.full_name}{repository.private ? " (Private)" : ""}</option>)}
              </select>
            </label>
            <label><span><GitBranch size={14} />Branch to pull / review</span>
              <select value={selectedBranch} onChange={(event) => { setSelectedBranch(event.target.value); setTargetBranch(event.target.value); clearRepositoryData(); }} disabled={!selectedRepository || loadingBranches || branches.length === 0}>
                <option value="">{loadingBranches ? "Loading branches..." : "Select a branch"}</option>
                {branches.map((branch) => <option key={branch.name} value={branch.name}>{branch.name}</option>)}
              </select>
            </label>
          </div>
          {selectedRepository && <div className="repo-selected-info"><FileCode2 size={16} /><span>{selectedRepository}</span>
            <a href={repositories.find((item) => item.full_name === selectedRepository)?.html_url} target="_blank" rel="noreferrer">View on GitHub <ExternalLink size={13} /></a>
          </div>}
          <button className="repo-review-button" onClick={pullRepository} disabled={!selectedRepository || !selectedBranch || pullLoading || loadingBranches}>
            {pullLoading ? <><Loader2 className="spin" size={18} />Pulling repository...</> : <><Download size={17} />Pull Repository Files</>}
          </button>
          {pullLoading && <div className="repo-progress"><div className="repo-progress-track"><div className="repo-progress-indeterminate" /></div><p>Retrieving repository files from GitHub...</p></div>}
        </section>

        {pullData && <section className="repo-pull-card">
          <div className="repo-section-heading">
            <div><div className="repo-eyebrow">REPOSITORY FILES</div><h2>Pulled Repository</h2><p>{pullData.repository || selectedRepository} · Branch: {pullData.branch || selectedBranch}</p></div>
            <span className="repo-connected-label"><CheckCircle2 size={15} />Pull complete</span>
          </div>
          <div className="repo-pull-stats">
            <div><span>Files pulled</span><strong>{pullData.file_count ?? pulledFiles.length}</strong></div>
            <div><span>Files available to edit</span><strong>{pulledFiles.length}</strong></div>
            <div><span>Skipped files</span><strong>{pullData.skipped_files ?? 0}</strong></div>
            <div><span>Tree truncated</span><strong>{pullData.tree_truncated ? "Yes" : "No"}</strong></div>
          </div>
          {pullData.tree_truncated && <div className="repo-incomplete-warning"><AlertTriangle size={20} /><div><strong>Repository file listing was truncated</strong><p>The backend reached its repository file limit. Not every repository file may be included in this pull.</p></div></div>}
          <div className="repo-code-workspace">
            <aside className="repo-code-sidebar">
              <div className="repo-code-sidebar-heading"><Code2 size={16} />Repository files</div>
              <div className="repo-file-search-wrap"><Search size={15} /><input className="repo-file-search" value={fileSearch} onChange={(event) => setFileSearch(event.target.value)} placeholder="Search files..." /></div>
              <div className="repo-code-file-list">
                {visibleFiles.map((file) => <button key={file.path} className={`repo-code-file ${selectedFile === file.path ? "active" : ""}`} onClick={() => { setSelectedFile(file.path); setPushResult(null); setPendingPush(null); setReviewData(null); }}>
                  <FileCode2 size={14} /><span>{file.path}</span>{file.dirty && <i title="Unsaved changes">●</i>}{file.isNew && <small>NEW</small>}
                </button>)}
                {visibleFiles.length === 0 && <p className="repo-muted">No matching files.</p>}
              </div>
              <button className="repo-add-file-button" onClick={() => setCreatingFile((value) => !value)}><Plus size={15} />Create new file</button>
              {creatingFile && <div className="repo-new-file-form"><input value={newFilePath} onChange={(event) => setNewFilePath(event.target.value)} placeholder="src/new_file.py" /><button onClick={addNewFile}>Create file</button></div>}
            </aside>
            <div className="repo-code-editor-panel">
              {currentFile ? <>
                <div className="repo-code-editor-heading"><div><FileCode2 size={16} /><strong>{currentFile.path}</strong>{currentFile.isNew && <span className="repo-new-file-tag">New file</span>}{currentFile.dirty && <span className="repo-unsaved-tag">Modified</span>}</div><span>{currentFile.content.length.toLocaleString()} characters</span></div>
                <textarea className="repo-code-editor" value={currentFile.content} onChange={(event) => updateCurrentFile(event.target.value)} spellCheck={false} aria-label={`Edit ${currentFile.path}`} />
                <div className="repo-editor-footer"><span>Only the file selected here will be sent when you push.</span><button className="repo-save-indicator" disabled={!currentFile.dirty}><Save size={14} />{currentFile.dirty ? "Changes pending" : "No local changes"}</button></div>
              </> : <div className="repo-editor-empty"><Code2 size={32} /><h3>Select a file to edit</h3><p>Choose a file from the list or create a new one.</p></div>}
            </div>
          </div>
        </section>}

        {pullData && <section className="repo-push-card">
          <div className="repo-section-heading"><div><div className="repo-eyebrow">FILE WORKFLOW</div><h2>Review and push one selected file</h2><p>PR Guardian reviews only this file first. A score below 100 pauses the push and lets you edit or explicitly push anyway.</p></div><Upload size={22} /></div>
          <div className="repo-push-selected-file"><FileCode2 size={17} /><span>{currentFile?.path || "Select a file above"}</span><strong>1 file only</strong></div>
          <div className="repo-push-target-options">
            <label><input type="radio" name="pushTarget" value="existing" checked={pushTarget === "existing"} onChange={() => setPushTarget("existing")} />Push to an existing branch</label>
            <label><input type="radio" name="pushTarget" value="new" checked={pushTarget === "new"} onChange={() => setPushTarget("new")} />Create a new branch</label>
          </div>
          {pushTarget === "existing" ? <label className="repo-push-field"><span>Destination branch</span><select value={targetBranch} onChange={(event) => setTargetBranch(event.target.value)}>
            {branches.map((branch) => <option key={branch.name} value={branch.name}>{branch.name}{branch.name === "main" ? " (main)" : ""}</option>)}
            {!branches.some((branch) => branch.name === "main") && <option value="main">main</option>}
          </select></label> : <div className="repo-push-field"><label htmlFor="repo-new-branch">New branch name</label><input id="repo-new-branch" value={newBranch} onChange={(event) => setNewBranch(event.target.value)} placeholder="feature/my-change" /></div>}
          <label className="repo-push-field"><span>Commit message</span><input value={commitMessage} onChange={(event) => setCommitMessage(event.target.value)} placeholder="Describe this change" /></label>
          <button className="repo-review-button" onClick={pushChanges} disabled={!currentFile || pushLoading || !commitMessage.trim() || (pushTarget === "new" && !newBranch.trim())}>
            {pushLoading ? <><Loader2 className="spin" size={18} />{fileReviewLoading ? "Reviewing selected file..." : "Pushing one file..."}</> : <><Upload size={17} />{pushTarget === "existing" ? `Review and push only this file to ${targetBranch}` : "Review, create branch and push this file"}</>}
          </button>
          {pendingPush && reviewData?.scope === "file" && <div className="repo-incomplete-warning repo-push-override-warning">
            <ShieldAlert size={20} />
            <div>
              <strong>Review suggestions found — file not pushed</strong>
              <p>{pendingPush.score == null ? "A quality score was not available." : `Current quality score: ${pendingPush.score}/100.`} Review the findings below. You can edit the file in the editor and run the review again, or explicitly override this warning.</p>
              <div className="repo-push-override-actions">
                <button type="button" className="repo-review-button" onClick={() => { setPendingPush(null); setReviewData(null); setSuccess("Edit the selected file, then run its review again."); }} disabled={pushLoading}>Edit file and review again</button>
                <button type="button" className="repo-review-button" onClick={pushAnyway} disabled={pushLoading}>{pushLoading ? "Pushing..." : "Push anyway"}</button>
              </div>
            </div>
          </div>}
          {pushResult && <div className="repo-push-result"><div className="repo-push-result-heading"><CheckCircle2 size={19} /><strong>{pushResult.message || "Push successful"}</strong></div>
            <p>Files pushed: <strong>{pushResult.files_pushed ?? 1}</strong></p>
            {pushResult.branch && <p>Branch: <strong>{pushResult.branch}</strong></p>}
            {pushResult.new_branch && <p>New branch: <strong>{pushResult.new_branch}</strong></p>}
            {pushResult.commit_sha && <p>Commit: <code>{pushResult.commit_sha}</code></p>}
            <div className="repo-push-links">{pushResult.branch_url && <a href={pushResult.branch_url} target="_blank" rel="noreferrer">View branch <ExternalLink size={13} /></a>}{pushResult.commit_url && <a href={pushResult.commit_url} target="_blank" rel="noreferrer">View commit <ExternalLink size={13} /></a>}</div>
          </div>}
        </section>}

        <section className="repo-selection-card">
          <div className="repo-section-heading"><div><div className="repo-eyebrow">FULL REPOSITORY WORKFLOW</div><h2>Repository-wide review</h2><p>Review every supported file in the selected branch and display all findings. This button never pushes or changes repository files.</p></div><ShieldCheck size={22} /></div>
          <button className="repo-review-button" onClick={startReview} disabled={!selectedRepository || !selectedBranch || reviewLoading || loadingBranches}>
            {reviewLoading ? <><Loader2 className="spin" size={18} />Reviewing repository...</> : <><Play size={17} />Review Entire Repository</>}
          </button>
          {reviewLoading && <div className="repo-progress"><div className="repo-progress-track"><div className="repo-progress-indeterminate" /></div><p>Reviewing repository files. This may take several minutes depending on repository size and local AI performance.</p></div>}
        </section>

        {reviewData && review && <section className="repo-results">
          <div className="repo-results-heading"><div><div className="repo-eyebrow">{reviewData.scope === "file" ? "SELECTED FILE REVIEW" : "REPOSITORY REVIEW REPORT"}</div><h2>{reviewData.repository}</h2><p>{reviewData.scope === "file" ? <>File: <strong>{reviewData.reviewed_file_paths?.[0] || "Selected file"}</strong>{" · "}</> : null}Branch: <strong>{reviewData.branch}</strong>{" · "}Review ID: #{reviewData.review_id}</p></div>
            <span className={review.review_complete ? "repo-status complete" : "repo-status incomplete"}>{review.review_complete ? <CheckCircle2 size={15} /> : <AlertTriangle size={15} />}{review.review_complete ? "Complete" : "Incomplete"}</span>
          </div>
          {!review.review_complete && <div className="repo-incomplete-warning"><ShieldAlert size={20} /><div><strong>Review coverage is incomplete</strong><p>Some files, AI batches, or static-analysis checks could not be completed. Do not interpret this report as a complete assessment of the repository.</p></div></div>}
          <div className="repo-stats-grid">
            <div className="repo-stat-card"><span>Quality Score</span><strong>{review.quality_score == null ? "N/A" : `${review.quality_score}/100`}</strong><small>{review.quality_score == null ? "Unavailable for incomplete review" : "Based on detected findings"}</small></div>
            <div className="repo-stat-card"><span>Files Reviewed</span><strong>{reviewData.reviewed_files}/{reviewData.file_count}</strong><small>Successfully reviewed files</small></div>
            <div className="repo-stat-card"><span>Total Findings</span><strong>{review.findings_count}</strong><small>Static and AI findings</small></div>
            <div className="repo-stat-card"><span>Skipped Files</span><strong>{reviewData.skipped_files}</strong><small>Files not fully reviewed</small></div>
          </div>
          <div className="repo-summary-card"><div className="repo-summary-icon"><ShieldCheck size={21} /></div><div><h3>Review Summary</h3><p>{review.summary}</p></div></div>
          <div className="repo-coverage-card"><h3>Review Coverage</h3><div className="repo-coverage-grid">
            <div><span>Total batches</span><strong>{reviewData.review_batches}</strong></div><div><span>Successful batches</span><strong>{reviewData.successful_batches}</strong></div><div><span>Failed batches</span><strong>{reviewData.failed_batches?.length || 0}</strong></div><div><span>Tree truncated</span><strong>{reviewData.tree_truncated ? "Yes" : "No"}</strong></div>
          </div>
          {reviewData.reviewed_file_paths?.length > 0 && <details className="repo-file-list"><summary>View successfully reviewed files ({reviewData.reviewed_file_paths.length})</summary>{reviewData.reviewed_file_paths.map((path) => <div key={path}><FileCode2 size={14} />{path}</div>)}</details>}</div>
          {reviewData.skipped_file_details?.length > 0 && <div className="repo-skipped-card"><h3><AlertTriangle size={18} />Skipped or unreviewable files</h3>{reviewData.skipped_file_details.map((file, index) => <div className="repo-skipped-item" key={`${file.path}-${index}`}><strong>{file.path}</strong><p>{file.reason}</p>{file.line_number && <small>Line {file.line_number}</small>}</div>)}</div>}
          {review.analysis_engine?.static_analysis_errors?.length > 0 && <div className="repo-skipped-card"><h3><AlertTriangle size={18} />Static analysis errors</h3>{review.analysis_engine.static_analysis_errors.map((item, index) => <div className="repo-skipped-item" key={`${item.file}-${index}`}><strong>{item.file}</strong><p>{item.error}</p></div>)}</div>}
          {reviewData.failed_batches?.length > 0 && <div className="repo-skipped-card"><h3><AlertTriangle size={18} />Failed review batches</h3>{reviewData.failed_batches.map((batch, index) => <div className="repo-skipped-item" key={`${batch.batch}-${index}`}><strong>Batch {batch.batch}: {batch.files?.join(", ")}</strong><p>{batch.error}</p></div>)}</div>}
          <div className="repo-findings-section">
            <div className="repo-findings-heading"><div><h2>Code Findings</h2><p>{reviewData.scope === "file" ? "Issues detected in the selected file only." : "Issues detected across your repository files."}</p></div><span className="repo-findings-total">{filteredFindings.length} shown</span></div>
            <div className="repo-severity-cards">{["critical", "high", "medium", "low"].map((severity) => <button key={severity} className={`repo-severity-card ${severity}`} onClick={() => setSeverityFilter(severityFilter === severity ? "all" : severity)}><span>{severity}</span><strong>{severityCounts[severity]}</strong></button>)}</div>
            <div className="repo-filters"><label>Severity<select value={severityFilter} onChange={(event) => setSeverityFilter(event.target.value)}><option value="all">All severities</option><option value="critical">Critical</option><option value="high">High</option><option value="medium">Medium</option><option value="low">Low</option><option value="info">Info</option></select></label>
              <label>Category<select value={categoryFilter} onChange={(event) => setCategoryFilter(event.target.value)}><option value="all">All categories</option>{categories.map((category) => <option key={category} value={category}>{category}</option>)}</select></label>
              <button className="repo-reset-filter" onClick={() => { setSeverityFilter("all"); setCategoryFilter("all"); }}>Reset filters</button>
            </div>
            {filteredFindings.length === 0 ? <div className="repo-empty-findings"><CheckCircle2 size={32} /><h3>{findings.length === 0 ? "No findings detected" : "No findings match these filters"}</h3><p>{findings.length === 0 ? "No issues were reported by the configured analysis tools. This does not guarantee that the code is free of defects or security vulnerabilities." : "Try changing your severity or category filters."}</p></div> :
              <div className="repo-grouped-findings">{Object.entries(groupedFindings).map(([file, items]) => {
                const isExpanded = expandedFiles[file] ?? true;
                return <div className="repo-file-group" key={file}><button className="repo-file-group-heading" onClick={() => toggleFile(file)}><span className="repo-file-name">{isExpanded ? <ChevronDown size={17} /> : <ChevronRight size={17} />}<FileCode2 size={17} />{file}</span><span className="repo-file-count">{items.length} {items.length === 1 ? "finding" : "findings"}</span></button>
                  {isExpanded && <div className="repo-file-findings">{items.map((finding, index) => <article className="repo-finding-card" key={`${file}-${finding.line_number}-${index}`}>
                    <div className="repo-finding-top"><span className={`repo-finding-severity ${getSeverityClass(finding.severity)}`}>{finding.severity || "Info"}</span><span className="repo-finding-category">{finding.category || "General"}</span>{finding.line_number && <span className="repo-finding-line">Line {finding.line_number}</span>}</div>
                    <h4>{finding.title || "Code finding"}</h4><p className="repo-finding-explanation">{finding.explanation || "No additional explanation provided."}</p>
                    {finding.evidence && <div className="repo-finding-evidence"><span>Evidence</span><code>{finding.evidence}</code></div>}
                    {finding.suggestion && <div className="repo-finding-suggestion"><strong>Suggested fix</strong><p>{finding.suggestion}</p></div>}
                    <div className="repo-finding-meta"><span>Source: {finding.source || "AI review"}</span>{typeof finding.confidence === "number" && <span>Confidence: {Math.round(finding.confidence * 100)}%</span>}</div>
                  </article>)}</div>}</div>;
              })}</div>}
          </div>
          {review.analysis_engine && <div className="repo-engine-footer"><span>AI model: {review.analysis_engine.ai_model || "Unavailable"}</span><span>Static languages: {review.analysis_engine.static_languages?.join(", ") || "None"}</span><span>AI available: {review.analysis_engine.ai_available ? "Yes" : "No"}</span></div>}
        </section>}
      </>}
    </div>
  );
}

export default RepositoryReview;
