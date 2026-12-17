import { useEffect, useState } from "react";

const API = "http://127.0.0.1:8000";

const SECTIONS = [
  "Overview",
  "Bulk Resume Approval",
  "New Jobs",
  "Best Matches",
  "Resume Versions",
  "Application Tracker",
  "Candidate Profile",
  "Interview Preparation",
  "Daily Reports",
  "Scheduler",
] as const;

type Section = (typeof SECTIONS)[number];

interface Job {
  id: number;
  source?: string;
  title: string;
  company: string;
  location: string;
  work_arrangement: string;
  match_score: number | null;
  required_skills: string[];
  apply_url: string;
}

interface Metrics {
  total_jobs: number;
  jobs_today: number;
  high_matches: number;
  eligible_jobs?: number;
  excluded_experience?: number;
  excluded_managerial?: number;
  experience_unknown?: number;
  indian_jobs?: number;
  remote_india_jobs?: number;
  worldwide_remote_india_jobs?: number;
  hybrid_jobs?: number;
  onsite_jobs?: number;
  jobs_2_5_yoe?: number;
  action_required?: number;
  failed_applications?: number;
  applications_prepared: number;
  applications_submitted: number;
  interviews: number;
  rejections: number;
  response_rate: number;
}

interface ResumeVersion {
  id: number;
  job_id: number;
  company: string;
  title: string;
  location: string;
  tailored_summary: string;
  created_at: string;
}

interface ApplicationItem {
  id: number;
  job_id: number;
  company: string;
  title: string;
  location: string;
  apply_url: string;
  match_score: number | null;
  status: string;
  updated_at: string;
}

interface DailyReport {
  id: number;
  report_date: string;
  jobs_discovered: number;
  high_matches: number;
  report_markdown: string;
}

export default function App() {
  const [section, setSection] = useState<Section>("Overview");
  const [jobs, setJobs] = useState<Job[]>([]);
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [resumes, setResumes] = useState<ResumeVersion[]>([]);
  const [applications, setApplications] = useState<ApplicationItem[]>([]);
  const [reports, setReports] = useState<DailyReport[]>([]);
  const [scheduler, setScheduler] = useState<any>(null);
  const [bulkItems, setBulkItems] = useState<any[]>([]);
  const [selectedIds, setSelectedIds] = useState<number[]>([]);
  const [profile, setProfile] = useState<Record<string, string>>({});
  const [missingFields, setMissingFields] = useState<string[]>([]);
  const [locationFilter, setLocationFilter] = useState("");
  const [arrangementFilter, setArrangementFilter] = useState("");
  const [sourceFilter, setSourceFilter] = useState("");
  const [minScore, setMinScore] = useState(0);
  const [statusMsg, setStatusMsg] = useState("");

  const loadData = async () => {
    try {
      const [jRes, mRes, rRes, aRes, pRes, repRes, bRes, sRes] = await Promise.all([
        fetch(`${API}/api/jobs?limit=100`),
        fetch(`${API}/api/metrics`),
        fetch(`${API}/api/resumes`),
        fetch(`${API}/api/applications`),
        fetch(`${API}/api/profile`),
        fetch(`${API}/api/reports`),
        fetch(`${API}/api/resumes/bulk-review`),
        fetch(`${API}/api/scheduler/status`),
      ]);
      if (jRes.ok) setJobs((await jRes.json()).jobs || []);
      if (mRes.ok) setMetrics(await mRes.json());
      if (rRes.ok) setResumes((await rRes.json()).resumes || []);
      if (aRes.ok) setApplications((await aRes.json()).applications || []);
      if (pRes.ok) {
        const pData = await pRes.json();
        setProfile(pData.profile || {});
        setMissingFields(pData.missing_fields || []);
      }
      if (repRes.ok) setReports((await repRes.json()).reports || []);
      if (bRes.ok) setBulkItems((await bRes.json()).items || []);
      if (sRes.ok) setScheduler(await sRes.json());
    } catch {
      setStatusMsg(
        "Static mode: local backend (127.0.0.1:8000) is not connected. View cloud data in private repo smart-hunt-ai-data or run ./scripts/smarthunt.sh start locally."
      );
    }
  };

  useEffect(() => {
    loadData();
  }, []);

  const runDiscovery = async () => {
    setStatusMsg("Discovering jobs...");
    const res = await fetch(`${API}/api/jobs/discover`, { method: "POST" });
    if (res.ok) {
      const data = await res.json();
      setStatusMsg(`Discovered ${data.discovered} jobs (${data.inserted} new).`);
      loadData();
    }
  };

  const prepareApp = async (jobId: number) => {
    setStatusMsg(`Preparing tailored resume & cover letter for job #${jobId}...`);
    const res = await fetch(`${API}/api/applications/${jobId}/prepare`, { method: "POST" });
    if (res.ok) {
      setStatusMsg(`Application #${jobId} prepared (Ready for Approval).`);
      loadData();
    }
  };

  const saveProfile = async () => {
    const res = await fetch(`${API}/api/profile`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(profile),
    });
    if (res.ok) {
      const pData = await res.json();
      setProfile(pData.profile || {});
      setMissingFields(pData.missing_fields || []);
      setStatusMsg("Candidate profile saved.");
    }
  };

  const bulkDecide = async (jobIds: number[], action: "approve" | "reject" | "request_changes") => {
    if (!jobIds.length) return;
    const res = await fetch(`${API}/api/applications/bulk-decision`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ job_ids: jobIds, action }),
    });
    if (res.ok) {
      setStatusMsg(`Updated ${jobIds.length} job(s) -> ${action}`);
      setSelectedIds([]);
      loadData();
    }
  };

  const runBatch = async (dryRun: boolean) => {
    setStatusMsg(dryRun ? "Running batch dry-run..." : "Verifying batch snapshot & submitting...");
    try {
      let url = `${API}/api/applications/batch-submit?dry_run=true`;
      if (!dryRun) {
        const prevRes = await fetch(`${API}/api/applications/batch-preview`);
        if (!prevRes.ok) {
          setStatusMsg("Failed to fetch batch preview.");
          return;
        }
        const prev = await prevRes.json();
        url = `${API}/api/applications/batch-submit?dry_run=false&confirm_batch=true&snapshot_hash=${prev.snapshot_hash}`;
      }
      const res = await fetch(url, { method: "POST" });
      if (res.ok) {
        const d = await res.json();
        setStatusMsg(`Batch processed ${d.processed} approved job(s) (excluded=${d.excluded}, dry_run=${d.dry_run}).`);
        loadData();
      } else {
        const err = await res.json().catch(() => ({}));
        setStatusMsg(err.detail || "Batch submission blocked.");
      }
    } catch {
      setStatusMsg("Batch request failed or timed out. Check backend logs.");
    }
  };

  const filteredJobs = jobs.filter((j) => {
    const locOk = !locationFilter || j.location.toLowerCase().includes(locationFilter.toLowerCase());
    const arrOk = !arrangementFilter || j.work_arrangement.toLowerCase() === arrangementFilter.toLowerCase();
    const srcOk = !sourceFilter || (j.source || "").toLowerCase().includes(sourceFilter.toLowerCase());
    const scoreOk = (j.match_score ?? 0) >= minScore;
    return locOk && arrOk && srcOk && scoreOk;
  });

  return (
    <div className="layout">
      <aside className="sidebar">
        <h1>SMART HUNT AI</h1>
        <p className="subtitle">Data Engineer Edition</p>
        <nav>
          {SECTIONS.map((s) => (
            <button
              key={s}
              className={section === s ? "nav-btn active" : "nav-btn"}
              onClick={() => setSection(s)}
            >
              {s}
            </button>
          ))}
        </nav>
      </aside>

      <main className="content">
        <header className="topbar">
          <h2>{section}</h2>
          <div className="actions">
            <button className="primary" onClick={runDiscovery}>
              Run Job Discovery
            </button>
          </div>
        </header>

        {statusMsg && <div className="banner">{statusMsg}</div>}

        {section === "Overview" && metrics && (
          <div className="grid">
            <div className="card"><span>Jobs Today</span><strong>{metrics.jobs_today}</strong></div>
            <div className="card"><span>Total Jobs</span><strong>{metrics.total_jobs}</strong></div>
            <div className="card"><span>Strong Matches (&ge;75%)</span><strong>{metrics.high_matches}</strong></div>
            <div className="card"><span>Eligible</span><strong>{metrics.eligible_jobs ?? 0}</strong></div>
            <div className="card"><span>Experience Unknown</span><strong>{metrics.experience_unknown ?? 0}</strong></div>
            <div className="card"><span>Excluded: Experience</span><strong>{metrics.excluded_experience ?? 0}</strong></div>
            <div className="card"><span>Excluded: Managerial</span><strong>{metrics.excluded_managerial ?? 0}</strong></div>
            <div className="card"><span>Indian Jobs</span><strong>{metrics.indian_jobs ?? 0}</strong></div>
            <div className="card"><span>Remote India</span><strong>{metrics.remote_india_jobs ?? 0}</strong></div>
            <div className="card"><span>Worldwide Remote (India)</span><strong>{metrics.worldwide_remote_india_jobs ?? 0}</strong></div>
            <div className="card"><span>Hybrid / On-site</span><strong>{(metrics.hybrid_jobs ?? 0) + (metrics.onsite_jobs ?? 0)}</strong></div>
            <div className="card"><span>2-5 YOE Suitable</span><strong>{metrics.jobs_2_5_yoe ?? 0}</strong></div>
            <div className="card"><span>Action Required</span><strong>{metrics.action_required ?? 0}</strong></div>
            <div className="card"><span>Failed</span><strong>{metrics.failed_applications ?? 0}</strong></div>
            <div className="card"><span>Prepared</span><strong>{metrics.applications_prepared}</strong></div>
            <div className="card"><span>Submitted</span><strong>{metrics.applications_submitted}</strong></div>
            <div className="card"><span>Interviews</span><strong>{metrics.interviews}</strong></div>
            <div className="card"><span>Rejections</span><strong>{metrics.rejections}</strong></div>
            <div className="card"><span>Response Rate</span><strong>{metrics.response_rate}%</strong></div>
          </div>
        )}

        {section === "Bulk Resume Approval" && (
          <div>
            <div className="filters">
              <button onClick={() => setSelectedIds(bulkItems.filter((b) => (b.match_score ?? 0) >= 50).map((b) => b.job_id))}>
                Select All Eligible
              </button>
              <button className="primary" onClick={() => bulkDecide(selectedIds, "approve")}>
                Approve Selected ({selectedIds.length})
              </button>
              <button onClick={() => bulkDecide(selectedIds, "reject")}>Reject Selected</button>
              <button onClick={() => runBatch(true)}>Run Batch (Dry Run)</button>
              <button className="primary" onClick={() => runBatch(false)}>Authorize &amp; Submit Batch</button>
            </div>
            <div className="job-list">
              {bulkItems.map((b) => (
                <div key={b.job_id} className="job-card">
                  <div>
                    <label>
                      <input
                        type="checkbox"
                        checked={selectedIds.includes(b.job_id)}
                        onChange={(e) =>
                          setSelectedIds(
                            e.target.checked
                              ? [...selectedIds, b.job_id]
                              : selectedIds.filter((id) => id !== b.job_id)
                          )
                        }
                      />{" "}
                      <strong>{b.company} — {b.title}</strong>
                    </label>
                    <p>{b.location} | Match: {b.match_score ?? 0}% | Status: {b.app_status} | Pages: {b.page_count} | Verified: {b.verification_status || "Pending"}</p>
                    <p className="skills">Missing Skills: {(b.missing_skills || []).join(", ") || "None"}</p>
                  </div>
                  <div className="job-actions">
                    <a href={`${API}/api/resumes/${b.resume_id}/download?format=pdf`} target="_blank" rel="noreferrer">PDF</a>
                    <a href={`${API}/api/resumes/${b.resume_id}/cover-letter?format=pdf`} target="_blank" rel="noreferrer">Cover</a>
                    <button onClick={() => bulkDecide([b.job_id], "approve")}>Approve</button>
                    <button onClick={() => bulkDecide([b.job_id], "reject")}>Reject</button>
                    <button onClick={() => bulkDecide([b.job_id], "request_changes")}>Changes</button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {(section === "New Jobs" || section === "Best Matches") && (
          <div>
            <div className="filters">
              <input
                placeholder="Filter by location (Hyderabad, Bangalore, Remote)..."
                value={locationFilter}
                onChange={(e) => setLocationFilter(e.target.value)}
              />
              <select
                value={arrangementFilter}
                onChange={(e) => setArrangementFilter(e.target.value)}
                style={{ padding: "8px", borderRadius: "6px", background: "#1e293b", color: "#fff", border: "1px solid #334155" }}
              >
                <option value="">All Arrangements</option>
                <option value="Remote">Remote</option>
                <option value="Hybrid">Hybrid</option>
                <option value="On-site">On-site</option>
              </select>
              <input
                placeholder="Portal (greenhouse, remoteok, remotive...)"
                value={sourceFilter}
                onChange={(e) => setSourceFilter(e.target.value)}
              />
              <input
                type="number"
                min={0}
                max={100}
                value={minScore}
                onChange={(e) => setMinScore(Number(e.target.value))}
                placeholder="Min Match %"
              />
            </div>
            <div className="job-list">
              {filteredJobs.map((j) => (
                <div key={j.id} className="job-card">
                  <div>
                    <h3>{j.title}</h3>
                    <p>{j.company} &bull; {j.location || "Unspecified"} ({j.work_arrangement})</p>
                    <p className="skills">Skills: {j.required_skills.join(", ") || "N/A"}</p>
                  </div>
                  <div className="job-actions">
                    <span className="badge">{j.match_score ?? 0}% Match</span>
                    <button onClick={() => prepareApp(j.id)}>Prepare Application</button>
                    <a href={j.apply_url} target="_blank" rel="noreferrer">Official URL</a>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {section === "Resume Versions" && (
          <div className="job-list">
            {resumes.map((r) => (
              <div key={r.id} className="job-card">
                <div>
                  <h3>{r.company} — {r.title}</h3>
                  <p className="skills">{r.tailored_summary}</p>
                  <p className="skills">Generated: {r.created_at}</p>
                </div>
                <div className="job-actions">
                  <a href={`${API}/api/resumes/${r.id}/download?format=pdf`} target="_blank" rel="noreferrer">Resume PDF</a>
                  <a href={`${API}/api/resumes/${r.id}/download?format=docx`} target="_blank" rel="noreferrer">Resume DOCX</a>
                  <a href={`${API}/api/resumes/${r.id}/cover-letter?format=pdf`} target="_blank" rel="noreferrer">Cover Letter PDF</a>
                </div>
              </div>
            ))}
          </div>
        )}

        {section === "Application Tracker" && (
          <div className="job-list">
            {applications.map((a) => (
              <div key={a.id} className="job-card">
                <div>
                  <h3>{a.company} — {a.title}</h3>
                  <p>{a.location} &bull; Match: {a.match_score ?? 0}% &bull; Updated: {a.updated_at}</p>
                </div>
                <div className="job-actions">
                  <span className="badge">{a.status}</span>
                  <a href={a.apply_url} target="_blank" rel="noreferrer">Job URL</a>
                </div>
              </div>
            ))}
          </div>
        )}

        {section === "Candidate Profile" && (
          <div className="card">
            <p>Missing required fields: {missingFields.length ? missingFields.join(", ") : "None"}</p>
            <div className="grid">
              {Object.entries(profile).map(([k, v]) => (
                <div key={k}>
                  <label style={{ display: "block", fontSize: "0.8rem", color: "#94a3b8" }}>{k}</label>
                  <input
                    style={{ width: "100%", padding: "6px", background: "#0f172a", color: "#fff", border: "1px solid #334155" }}
                    value={v}
                    onChange={(e) => setProfile({ ...profile, [k]: e.target.value })}
                  />
                </div>
              ))}
            </div>
            <button className="primary" style={{ marginTop: "16px" }} onClick={saveProfile}>Save Profile</button>
          </div>
        )}

        {section === "Daily Reports" && (
          <div className="job-list">
            {reports.map((rep) => (
              <div key={rep.id} className="card">
                <h3>{rep.report_date} (Discovered: {rep.jobs_discovered}, High Matches: {rep.high_matches})</h3>
                <pre style={{ whiteSpace: "pre-wrap", fontSize: "0.85rem" }}>{rep.report_markdown}</pre>
              </div>
            ))}
          </div>
        )}

        {section === "Interview Preparation" && (
          <div className="card">
            <p>Select a job and call <code>POST /api/jobs/&lt;id&gt;/interview-prep</code> to generate JD-prioritized SQL, PySpark, AWS, Databricks, and Snowflake questions.</p>
          </div>
        )}

        {section === "Scheduler" && scheduler && (
          <div>
            <div className="filters">
              <button
                className="primary"
                onClick={async () => {
                  await fetch(`${API}/api/scheduler/${scheduler.enabled ? "pause" : "resume"}`, { method: "POST" });
                  loadData();
                }}
              >
                {scheduler.enabled ? "Pause Hourly Scheduler" : "Resume Hourly Scheduler"}
              </button>
            </div>
            <div className="grid" style={{ marginBottom: "16px" }}>
              <div className="card"><span>Status</span><strong>{scheduler.enabled ? "Enabled (3600s)" : "Paused"}</strong></div>
              <div className="card"><span>Last Run</span><strong style={{ fontSize: "0.9rem" }}>{scheduler.last_run?.started_at || "None"}</strong></div>
              <div className="card"><span>Next Scheduled</span><strong style={{ fontSize: "0.9rem" }}>{scheduler.next_execution || "Paused"}</strong></div>
              <div className="card"><span>Last Discovered</span><strong>{scheduler.last_run?.jobs_discovered ?? 0}</strong></div>
              <div className="card"><span>Resumes Generated</span><strong>{scheduler.last_run?.resumes_generated ?? 0}</strong></div>
            </div>
            <div className="job-list">
              {(scheduler.history || []).map((h: any) => (
                <div key={h.id} className="card">
                  <strong>{h.started_at}</strong> — {h.status} ({h.duration_seconds}s) | Discovered: {h.jobs_discovered}, Resumes: {h.resumes_generated}, Errors: {(h.errors || []).length}
                </div>
              ))}
            </div>
          </div>
        )}
      </main>
    </div>
  );
}
