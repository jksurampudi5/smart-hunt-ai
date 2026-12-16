import { useEffect, useState } from "react";

const API = "http://127.0.0.1:8000";

const SECTIONS = [
  "Overview",
  "New Jobs",
  "Best Matches",
  "Resume Versions",
  "Application Tracker",
  "Interview Preparation",
  "Skills Gap Analysis",
  "Daily Reports",
  "Settings",
] as const;

type Section = (typeof SECTIONS)[number];

interface Job {
  id: number;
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
  applications_prepared: number;
  applications_submitted: number;
  interviews: number;
  rejections: number;
  response_rate: number;
}

export default function App() {
  const [section, setSection] = useState<Section>("Overview");
  const [jobs, setJobs] = useState<Job[]>([]);
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [locationFilter, setLocationFilter] = useState("");
  const [minScore, setMinScore] = useState(0);
  const [statusMsg, setStatusMsg] = useState("");

  const loadData = async () => {
    try {
      const [jRes, mRes] = await Promise.all([
        fetch(`${API}/api/jobs?limit=100`),
        fetch(`${API}/api/metrics`),
      ]);
      if (jRes.ok) {
        const jData = await jRes.json();
        setJobs(jData.jobs || []);
      }
      if (mRes.ok) {
        setMetrics(await mRes.json());
      }
    } catch {
      setStatusMsg("Backend offline. Run ./scripts/smarthunt.sh start");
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
    setStatusMsg(`Preparing tailored resume for job #${jobId}...`);
    const res = await fetch(`${API}/api/applications/${jobId}/prepare`, { method: "POST" });
    if (res.ok) {
      setStatusMsg(`Application #${jobId} is Ready for Approval.`);
      loadData();
    }
  };

  const filteredJobs = jobs.filter((j) => {
    const locOk = !locationFilter || j.location.toLowerCase().includes(locationFilter.toLowerCase());
    const scoreOk = (j.match_score ?? 0) >= minScore;
    return locOk && scoreOk;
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
            <div className="card"><span>High Matches (&ge;75%)</span><strong>{metrics.high_matches}</strong></div>
            <div className="card"><span>Prepared</span><strong>{metrics.applications_prepared}</strong></div>
            <div className="card"><span>Submitted</span><strong>{metrics.applications_submitted}</strong></div>
            <div className="card"><span>Interviews</span><strong>{metrics.interviews}</strong></div>
            <div className="card"><span>Rejections</span><strong>{metrics.rejections}</strong></div>
            <div className="card"><span>Response Rate</span><strong>{metrics.response_rate}%</strong></div>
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

        {section !== "Overview" && section !== "New Jobs" && section !== "Best Matches" && (
          <div className="card">
            <p>Connected to SQLite backend. Use the API or CLI (<code>./scripts/smarthunt.sh</code>) to populate and manage {section.toLowerCase()}.</p>
          </div>
        )}
      </main>
    </div>
  );
}
