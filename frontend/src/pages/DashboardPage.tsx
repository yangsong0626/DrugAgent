import {
  Activity,
  ArrowRight,
  BarChart3,
  Boxes,
  Building2,
  CheckCircle2,
  CircleDashed,
  ClipboardList,
  Compass,
  Database,
  FileText,
  Flame,
  FlaskConical,
  Handshake,
  Network,
  ShieldCheck,
  ShoppingCart,
  Sparkles,
  Table2,
  Target,
  Trophy,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import type { CSSProperties, ReactNode } from "react";
import { fetchCommercialCatalogs, fetchInvestmentReadiness, fetchPilotPackage, fetchProjectTimeline, fetchValidationBenchmark, inferAssayColumns } from "../api/client";
import type { CommercialCatalog, ColumnInference, DecisionLogRecord, InvestmentReadiness, MoleculeRecord, PilotPackage, PilotPackageResponse, ValidationBenchmark } from "../types/molecule";

interface DashboardPageProps {
  uploadId?: string;
  projectId?: string;
  projectName?: string;
  molecules: MoleculeRecord[];
  onNavigate: (tab: "upload" | "molecules" | "sar" | "design" | "enumerate" | "report") => void;
}

export function DashboardPage({ uploadId, projectId, projectName, molecules, onNavigate }: DashboardPageProps) {
  const [columns, setColumns] = useState<ColumnInference | null>(null);
  const [timeline, setTimeline] = useState<DecisionLogRecord[]>([]);
  const [catalogs, setCatalogs] = useState<CommercialCatalog[]>([]);
  const [investmentReadiness, setInvestmentReadiness] = useState<InvestmentReadiness | null>(null);
  const [pilotPackage, setPilotPackage] = useState<PilotPackageResponse | null>(null);
  const [validationBenchmark, setValidationBenchmark] = useState<ValidationBenchmark | null>(null);

  useEffect(() => {
    const scope = projectId ? { projectId } : uploadId ? { uploadId } : null;
    if (!scope) return;
    inferAssayColumns(scope).then(setColumns).catch(() => undefined);
  }, [projectId, uploadId]);

  useEffect(() => {
    fetchCommercialCatalogs().then(setCatalogs).catch(() => undefined);
  }, []);

  useEffect(() => {
    if (!projectId) return;
    fetchProjectTimeline(projectId).then(setTimeline).catch(() => undefined);
  }, [projectId]);

  useEffect(() => {
    const scope = projectId ? { projectId } : uploadId ? { uploadId } : null;
    if (!scope) {
      setInvestmentReadiness(null);
      setPilotPackage(null);
      setValidationBenchmark(null);
      return;
    }
    fetchInvestmentReadiness(scope).then(setInvestmentReadiness).catch(() => setInvestmentReadiness(null));
    fetchPilotPackage(scope).then(setPilotPackage).catch(() => setPilotPackage(null));
    fetchValidationBenchmark(scope).then(setValidationBenchmark).catch(() => setValidationBenchmark(null));
  }, [projectId, uploadId, timeline.length, catalogs.length]);

  const stats = useMemo(() => buildStats(molecules), [molecules]);
  const enamineCatalog = catalogs.find((catalog) => catalog.source_type === "enamine_real" || /enamine|real/i.test(catalog.filename));
  const sprint = useMemo(
    () => buildSprint({ molecules, columns, stats, enamineCatalog, timeline }),
    [columns, enamineCatalog, molecules, stats, timeline],
  );

  return (
    <section className="page-section dashboard-page">
      <div className="section-heading with-actions dashboard-heading">
        <div>
          <p className="eyebrow">Project dashboard</p>
          <h2>{projectName ?? "Drug discovery workspace"}</h2>
        </div>
        <button className="primary-button" onClick={() => onNavigate(uploadId ? "design" : "upload")}>
          {uploadId ? <Network size={16} /> : <Database size={16} />}
          {uploadId ? "Open design" : "Upload data"}
        </button>
      </div>

      <div className="dashboard-kpis">
        <KpiCard icon={<FlaskConical size={20} />} label="Compounds" value={molecules.length.toLocaleString()} note={uploadId ? "Loaded in active project" : "No active upload"} />
        <KpiCard icon={<Table2 size={20} />} label="Potency endpoint" value={columns?.recommended_potency_column ?? "-"} note={`${columns?.recommended_admet_columns.length ?? 0} ADMET columns detected`} />
        <KpiCard icon={<Boxes size={20} />} label="Series" value={stats.clusterCount ? stats.clusterCount.toString() : "-"} note={stats.namedCount ? `${stats.namedCount} named compounds` : "Cluster after upload"} />
        <KpiCard icon={<ShoppingCart size={20} />} label="Enamine REAL" value={enamineCatalog ? enamineCatalog.compound_count.toLocaleString() : "-"} note={enamineCatalog?.filename ?? "Upload REAL catalog for buyable analogs"} />
      </div>

      <SprintPanel sprint={sprint} onNavigate={onNavigate} />

      <InvestmentReadinessPanel readiness={investmentReadiness} onNavigate={onNavigate} />

      <ValidationBenchmarkPanel benchmark={validationBenchmark} onNavigate={onNavigate} />

      <CustomerPilotPanel packagePlan={pilotPackage} onNavigate={onNavigate} />

      <div className="dashboard-grid">
        <div className="workflow-panel">
          <div className="panel-title">
            <ClipboardList size={18} />
            <strong>Discovery workflow</strong>
          </div>
          <WorkflowAction icon={<Database size={18} />} title="Ingest and normalize compounds" detail="CSV, SDF, patent PDFs, commercial catalogs" enabled onClick={() => onNavigate("upload")} />
          <WorkflowAction icon={<FlaskConical size={18} />} title="Review compound table" detail="Structures, descriptors, clusters, exports" enabled={Boolean(uploadId)} onClick={() => onNavigate("molecules")} />
          <WorkflowAction icon={<Table2 size={18} />} title="Analyze SAR" detail="Endpoint inference, R-group tables, matched evidence" enabled={Boolean(uploadId || projectId)} onClick={() => onNavigate("sar")} />
          <WorkflowAction icon={<Sparkles size={18} />} title="Generate ideas" detail="Next-round hypotheses, route, chemist feedback" enabled={Boolean(uploadId || projectId)} onClick={() => onNavigate("design")} />
          <WorkflowAction icon={<Network size={18} />} title="Enumerate library" detail="SyntheMol reactions, building-block space, 10k map" enabled={Boolean(uploadId)} onClick={() => onNavigate("enumerate")} />
          <WorkflowAction icon={<FileText size={18} />} title="Generate project report" detail="Briefing, design proposal, decision context" enabled={Boolean(uploadId || projectId)} onClick={() => onNavigate("report")} />
        </div>

        <div className="readiness-panel">
          <div className="panel-title">
            <Activity size={18} />
            <strong>Readiness checks</strong>
          </div>
          <ReadinessRow label="Compound structures" state={molecules.length > 0 ? "ready" : "missing"} detail={molecules.length ? `${molecules.length} valid structures` : "Upload project compounds"} />
          <ReadinessRow label="Potency column" state={columns?.recommended_potency_column ? "ready" : "missing"} detail={columns?.recommended_potency_column ?? "No endpoint inferred yet"} />
          <ReadinessRow label="ADMET context" state={(columns?.recommended_admet_columns.length ?? 0) > 0 ? "ready" : "optional"} detail={columns?.recommended_admet_columns.slice(0, 3).join(", ") || "Optional but useful for MPO"} />
          <ReadinessRow label="Commercial analog source" state={enamineCatalog ? "ready" : "missing"} detail={enamineCatalog ? enamineCatalog.filename : "Upload Enamine REAL CXSMILES"} />
          <ReadinessRow label="Decision history" state={timeline.length > 0 ? "ready" : "optional"} detail={timeline.length ? `${timeline.length} timeline entries` : "Captured as chemists give feedback"} />
        </div>

        <div className="timeline-panel">
          <div className="panel-title">
            <ClipboardList size={18} />
            <strong>Recent decisions</strong>
          </div>
          {timeline.length ? (
            timeline.slice(0, 5).map((entry) => (
              <div className="timeline-item" key={entry.id}>
                <span>{entry.entry_type.replace("_", " ")}</span>
                <strong>{entry.title}</strong>
                <small>{entry.created_at}</small>
              </div>
            ))
          ) : (
            <div className="dashboard-empty-state">Design feedback, report generation, and make/buy decisions will appear here.</div>
          )}
        </div>
      </div>
    </section>
  );
}

function CustomerPilotPanel({
  packagePlan,
  onNavigate,
}: {
  packagePlan: PilotPackageResponse | null;
  onNavigate: (tab: "upload" | "molecules" | "sar" | "design" | "enumerate" | "report") => void;
}) {
  const [selectedId, setSelectedId] = useState("");

  useEffect(() => {
    if (packagePlan?.recommended_package_id) {
      setSelectedId(packagePlan.recommended_package_id);
    }
  }, [packagePlan?.recommended_package_id]);

  if (!packagePlan) {
    return (
      <div className="customer-pilot-panel empty">
        <Handshake size={22} />
        <div>
          <strong>Customer pilot package</strong>
          <span>Upload project data to convert the platform into buyer-specific pilot offers.</span>
        </div>
      </div>
    );
  }

  const selected = packagePlan.packages.find((item) => item.id === selectedId) ?? packagePlan.packages[0];
  return (
    <div className="customer-pilot-panel">
      <div className="customer-pilot-header">
        <div>
          <p className="eyebrow">Customer wedge</p>
          <h3>{packagePlan.recommended_wedge}</h3>
          <span>{packagePlan.positioning}</span>
        </div>
        <button className="primary-button" onClick={() => onNavigate("report")}>
          <FileText size={16} />
          Package report
        </button>
      </div>

      <div className="buyer-tabs" aria-label="Buyer pilot packages">
        {packagePlan.packages.map((item) => (
          <button className={item.id === selected.id ? "active" : ""} key={item.id} onClick={() => setSelectedId(item.id)}>
            <Building2 size={15} />
            {item.buyer}
            <span>{item.fit_score}</span>
          </button>
        ))}
      </div>

      {selected && <PilotPackageDetail pilot={selected} questions={packagePlan.discovery_questions} redFlags={packagePlan.red_flags} />}
    </div>
  );
}

function PilotPackageDetail({
  pilot,
  questions,
  redFlags,
}: {
  pilot: PilotPackage;
  questions: string[];
  redFlags: string[];
}) {
  return (
    <div className="pilot-detail-grid">
      <div className="pilot-main-card">
        <div className="pilot-title-row">
          <strong>{pilot.wedge}</strong>
          <span>{pilot.price_test}</span>
        </div>
        <p>{pilot.promise}</p>
        <div className="objection-box">
          <span>Likely pushback</span>
          <strong>{pilot.buyer_objection}</strong>
          <small>{pilot.counter}</small>
        </div>
      </div>

      <PilotList title="48-hour deliverables" items={pilot.deliverables} />
      <PilotList title="Success metrics" items={pilot.success_metrics} />
      <PilotList title="Sales motion" items={pilot.sales_motion} />
      <PilotList title="Discovery questions" items={questions.slice(0, 4)} />
      <PilotList title="Do not pitch" items={redFlags.slice(0, 4)} />
    </div>
  );
}

function PilotList({ title, items }: { title: string; items: string[] }) {
  return (
    <div className="pilot-list-card">
      <h4>{title}</h4>
      <ul>
        {items.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
    </div>
  );
}

function InvestmentReadinessPanel({
  readiness,
  onNavigate,
}: {
  readiness: InvestmentReadiness | null;
  onNavigate: (tab: "upload" | "molecules" | "sar" | "design" | "enumerate" | "report") => void;
}) {
  if (!readiness) {
    return (
      <div className="investment-readiness-panel empty">
        <ShieldCheck size={22} />
        <div>
          <strong>Investment evidence pack</strong>
          <span>Upload assay-backed compounds to score validation, moat, business readiness, and execution risk.</span>
        </div>
      </div>
    );
  }

  const weakestDimension = [...readiness.dimensions].sort((left, right) => left.score - right.score)[0];
  return (
    <div className="investment-readiness-panel">
      <div className="investment-readiness-header">
        <div className="readiness-score-block">
          <div className={`readiness-score readiness-score-${readiness.stage.toLowerCase().replace(/\s+/g, "-")}`}>
            <span>{readiness.score}</span>
            <small>/100</small>
          </div>
          <div>
            <p className="eyebrow">Fundraising readiness</p>
            <h3>{readiness.stage}</h3>
            <span>{readiness.summary}</span>
          </div>
        </div>
        <button className="secondary-button" onClick={() => onNavigate(weakestDimension?.id === "validation" ? "sar" : weakestDimension?.id === "business" ? "report" : "design")}>
          <Target size={16} />
          Fix weakest gap
        </button>
      </div>

      <div className="readiness-dimension-grid">
        {readiness.dimensions.map((dimension) => (
          <div className={`readiness-dimension readiness-level-${dimension.level}`} key={dimension.id}>
            <div>
              <strong>{dimension.label}</strong>
              <span>{dimension.level}</span>
            </div>
            <meter min={0} max={100} value={dimension.score} />
            <small>{dimension.score}/100</small>
          </div>
        ))}
      </div>

      <div className="investment-readiness-grid">
        <div>
          <h4>Likely investor objections</h4>
          <ul>
            {readiness.investor_objections.slice(0, 4).map((objection) => (
              <li key={objection}>{objection}</li>
            ))}
          </ul>
        </div>
        <div>
          <h4>Evidence assets</h4>
          <ul>
            {readiness.evidence_assets.slice(0, 4).map((asset) => (
              <li key={asset}>{asset}</li>
            ))}
          </ul>
        </div>
        <div>
          <h4>Next de-risking moves</h4>
          <ul>
            {readiness.next_actions.slice(0, 4).map((action) => (
              <li key={action}>{action}</li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}

function ValidationBenchmarkPanel({
  benchmark,
  onNavigate,
}: {
  benchmark: ValidationBenchmark | null;
  onNavigate: (tab: "upload" | "molecules" | "sar" | "design" | "enumerate" | "report") => void;
}) {
  if (!benchmark) {
    return (
      <div className="validation-benchmark-panel empty">
        <BarChart3 size={22} />
        <div>
          <strong>Validation benchmark</strong>
          <span>Upload a historical SAR set to see which scientific claims are supported and which need evidence.</span>
        </div>
      </div>
    );
  }

  const weakestProtocol = [...benchmark.protocols].sort((left, right) => left.score - right.score)[0];
  const nextTab = weakestProtocol?.id === "make_buy_grounding" ? "enumerate" : weakestProtocol?.id === "human_preference_calibration" ? "design" : "sar";
  return (
    <div className="validation-benchmark-panel">
      <div className="validation-benchmark-header">
        <div className="validation-score-block">
          <div className={`validation-score validation-level-${benchmark.level}`}>
            <span>{benchmark.score}</span>
            <small>/100</small>
          </div>
          <div>
            <p className="eyebrow">Scientific validation</p>
            <h3>{benchmark.level.replace(/-/g, " ")}</h3>
            <span>{benchmark.summary}</span>
          </div>
        </div>
        <button className="secondary-button" onClick={() => onNavigate(nextTab)}>
          <Target size={16} />
          Build evidence
        </button>
      </div>

      <div className="validation-protocol-grid">
        {benchmark.protocols.map((protocol) => (
          <div className={`validation-protocol protocol-${protocol.status}`} key={protocol.id}>
            <div>
              <strong>{protocol.label}</strong>
              <span>{protocol.status}</span>
            </div>
            <meter min={0} max={100} value={protocol.score} />
            <small>{protocol.minimum_to_pass}</small>
          </div>
        ))}
      </div>

      <div className="validation-claims-grid">
        <div>
          <h4>Claims we can make</h4>
          <ul>
            {benchmark.current_claims.slice(0, 4).map((claim) => (
              <li key={claim}>{claim}</li>
            ))}
          </ul>
        </div>
        <div>
          <h4>Claims still blocked</h4>
          <ul>
            {benchmark.blocked_claims.slice(0, 4).map((claim) => (
              <li key={claim}>{claim}</li>
            ))}
          </ul>
        </div>
        <div>
          <h4>Next validation moves</h4>
          <ul>
            {benchmark.next_actions.slice(0, 4).map((action) => (
              <li key={action}>{action}</li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}

type SprintMilestone = {
  id: string;
  title: string;
  detail: string;
  tab: "upload" | "molecules" | "sar" | "design" | "enumerate" | "report";
  completed: boolean;
};

type SprintState = {
  completedCount: number;
  momentumScore: number;
  milestones: SprintMilestone[];
  nextMove: SprintMilestone;
  badge: string;
};

function KpiCard({ icon, label, value, note }: { icon: ReactNode; label: string; value: string; note: string }) {
  return (
    <div className="dashboard-kpi">
      {icon}
      <span>{label}</span>
      <strong>{value}</strong>
      <small>{note}</small>
    </div>
  );
}

function SprintPanel({
  sprint,
  onNavigate,
}: {
  sprint: SprintState;
  onNavigate: (tab: "upload" | "molecules" | "sar" | "design" | "enumerate" | "report") => void;
}) {
  return (
    <div className="sprint-panel">
      <div className="sprint-score">
        <div className="score-orbit" style={{ "--score": `${sprint.momentumScore}%` } as CSSProperties} aria-label={`${sprint.momentumScore}% project momentum`}>
          <span>{sprint.momentumScore}</span>
          <small>%</small>
        </div>
        <div>
          <p className="eyebrow">Optimization sprint</p>
          <h3>{sprint.badge}</h3>
          <span>
            {sprint.completedCount} of {sprint.milestones.length} momentum checks complete
          </span>
        </div>
      </div>

      <div className="sprint-next-card">
        <Compass size={18} />
        <div>
          <strong>{sprint.nextMove.title}</strong>
          <span>{sprint.nextMove.detail}</span>
        </div>
        <button className="secondary-button" onClick={() => onNavigate(sprint.nextMove.tab)}>
          <ArrowRight size={16} />
          Open
        </button>
      </div>

      <div className="sprint-badges" aria-label="Project streak signals">
        <span>
          <Flame size={15} />
          {sprint.completedCount ? "Momentum live" : "Ready to start"}
        </span>
        <span>
          <Trophy size={15} />
          {sprint.milestones.length - sprint.completedCount} checks to decision
        </span>
      </div>

      <div className="sprint-milestones">
        {sprint.milestones.map((milestone) => (
          <button className={milestone.completed ? "complete" : ""} key={milestone.id} onClick={() => onNavigate(milestone.tab)}>
            {milestone.completed ? <CheckCircle2 size={16} /> : <CircleDashed size={16} />}
            <span>
              <strong>{milestone.title}</strong>
              <small>{milestone.detail}</small>
            </span>
          </button>
        ))}
      </div>
    </div>
  );
}

function WorkflowAction({ icon, title, detail, enabled, onClick }: { icon: ReactNode; title: string; detail: string; enabled: boolean; onClick: () => void }) {
  return (
    <button className="workflow-action" disabled={!enabled} onClick={onClick}>
      {icon}
      <span>
        <strong>{title}</strong>
        <small>{detail}</small>
      </span>
      <ArrowRight size={16} />
    </button>
  );
}

function ReadinessRow({ label, state, detail }: { label: string; state: "ready" | "missing" | "optional"; detail: string }) {
  return (
    <div className={`readiness-row readiness-${state}`}>
      <span>{state}</span>
      <div>
        <strong>{label}</strong>
        <small>{detail}</small>
      </div>
    </div>
  );
}

function buildStats(molecules: MoleculeRecord[]) {
  return {
    clusterCount: new Set(molecules.map((molecule) => molecule.cluster_id).filter((clusterId) => clusterId !== null)).size,
    namedCount: molecules.filter((molecule) => molecule.name).length,
  };
}

function buildSprint({
  molecules,
  columns,
  stats,
  enamineCatalog,
  timeline,
}: {
  molecules: MoleculeRecord[];
  columns: ColumnInference | null;
  stats: ReturnType<typeof buildStats>;
  enamineCatalog?: CommercialCatalog;
  timeline: DecisionLogRecord[];
}): SprintState {
  const hasReport = timeline.some((entry) => /report|briefing|proposal/i.test(`${entry.entry_type} ${entry.title}`));
  const hasDesignFeedback = timeline.some((entry) => /feedback|design|decision/i.test(`${entry.entry_type} ${entry.title}`));
  const milestones: SprintMilestone[] = [
    {
      id: "upload",
      title: "Seed the project",
      detail: molecules.length ? `${molecules.length} compounds loaded` : "Import compounds",
      tab: "upload",
      completed: molecules.length > 0,
    },
    {
      id: "series",
      title: "Map the series",
      detail: stats.clusterCount ? `${stats.clusterCount} clusters found` : "Cluster compounds",
      tab: "molecules",
      completed: stats.clusterCount > 0,
    },
    {
      id: "assay",
      title: "Lock the endpoint",
      detail: columns?.recommended_potency_column ?? "Choose potency signal",
      tab: "sar",
      completed: Boolean(columns?.recommended_potency_column),
    },
    {
      id: "make-buy",
      title: "Open make/buy lanes",
      detail: enamineCatalog ? `${enamineCatalog.compound_count.toLocaleString()} REAL compounds` : "Attach REAL catalog",
      tab: "enumerate",
      completed: Boolean(enamineCatalog),
    },
    {
      id: "preference",
      title: "Teach the agent",
      detail: hasDesignFeedback ? "Preference loop active" : "Like or reject designs",
      tab: "design",
      completed: hasDesignFeedback,
    },
    {
      id: "brief",
      title: "Package the story",
      detail: hasReport ? "Decision record exists" : "Generate a briefing",
      tab: "report",
      completed: hasReport,
    },
  ];
  const completedCount = milestones.filter((milestone) => milestone.completed).length;
  const nextMove = milestones.find((milestone) => !milestone.completed) ?? milestones[milestones.length - 1];
  const momentumScore = Math.round((completedCount / milestones.length) * 100);

  return {
    completedCount,
    momentumScore,
    milestones,
    nextMove,
    badge: sprintBadge(momentumScore),
  };
}

function sprintBadge(score: number) {
  if (score >= 100) return "Decision-ready program";
  if (score >= 67) return "Active optimization loop";
  if (score >= 34) return "Promising project engine";
  return "Fresh discovery sprint";
}
