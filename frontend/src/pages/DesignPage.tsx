import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Eraser,
  FlaskConical,
  Loader2,
  Network,
  Pencil,
  Save,
  Search,
  ShoppingCart,
  Sparkles,
  ThumbsDown,
  ThumbsUp,
} from "lucide-react";
import { Editor } from "ketcher-react";
import "ketcher-react/dist/index.css";
import { StandaloneStructServiceProvider } from "ketcher-standalone";
import type { Ketcher } from "ketcher-core";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  analogStructureUrl,
  annotateHumanDesign,
  fetchCommercialCatalogs,
  generateDesignSpace,
  generateNextRoundDesign,
  inferAssayColumns,
  searchCommercialAnalogs,
  submitDesignFeedback,
  uploadCommercialCatalog,
} from "../api/client";
import type {
  CommercialAnalogSearch,
  CommercialCatalog,
  DesignFeedbackRecord,
  DesignSpace,
  DesignSpaceCluster,
  DesignSpacePoint,
  HumanDesign,
  NextRoundDesign,
  NextRoundRecommendation,
} from "../types/molecule";

type RecommendationView = "balanced" | "top" | "easy" | "low-risk" | "all";
type DesignFeedbackValue = "like" | "dislike";

interface DesignPageProps {
  uploadId?: string;
  projectId?: string;
}

const CLUSTER_COLORS = [
  "#23675e",
  "#b83245",
  "#c7831f",
  "#2f6fad",
  "#7c4d9e",
  "#4f7d2d",
  "#9d4f2d",
  "#1f7a8c",
  "#8c5f1f",
  "#4f6272",
];

const SKETCH_SNIPPETS = [
  { label: "Aspirin", smiles: "CC(=O)Oc1ccccc1C(=O)O" },
  { label: "Anilide", smiles: "CC(=O)Nc1ccccc1" },
  { label: "Piperazine", smiles: "CN1CCN(c2ccccc2)CC1" },
  { label: "Sulfonamide", smiles: "NS(=O)(=O)c1ccccc1" },
];

const FEEDBACK_REASONS: Record<DesignFeedbackValue, string[]> = {
  like: [
    "Strong SAR hypothesis",
    "Good make/test candidate",
    "Improves property balance",
    "Useful vector exploration",
  ],
  dislike: [
    "Too lipophilic",
    "Synthetic pain",
    "Weak SAR rationale",
    "Permeability risk",
    "Liability motif",
    "IP concern",
  ],
};

export function DesignPage({ uploadId, projectId }: DesignPageProps) {
  const [designSpace, setDesignSpace] = useState<DesignSpace | null>(null);
  const [nextRound, setNextRound] = useState<NextRoundDesign | null>(null);
  const [targetCount, setTargetCount] = useState(10000);
  const [forceDesignRefresh, setForceDesignRefresh] = useState(false);
  const [recommendationCount, setRecommendationCount] = useState(24);
  const [potencyColumn, setPotencyColumn] = useState("");
  const [admetColumns, setAdmetColumns] = useState("");
  const [selectedCluster, setSelectedCluster] = useState<number | null>(null);
  const [isDesigning, setIsDesigning] = useState(false);
  const [isRecommending, setIsRecommending] = useState(false);
  const [feedbackBySmiles, setFeedbackBySmiles] = useState<Record<string, DesignFeedbackRecord>>({});
  const [selectedRoute, setSelectedRoute] = useState<NextRoundRecommendation | null>(null);
  const [commercialCatalogs, setCommercialCatalogs] = useState<CommercialCatalog[]>([]);
  const [selectedCatalogId, setSelectedCatalogId] = useState("");
  const [minCommercialSimilarity, setMinCommercialSimilarity] = useState(0.7);
  const [isUploadingCatalog, setIsUploadingCatalog] = useState(false);
  const [isSearchingCommercial, setIsSearchingCommercial] = useState(false);
  const [sketchSmiles, setSketchSmiles] = useState("");
  const [sketchSourceSmiles, setSketchSourceSmiles] = useState("");
  const [sketchSourceLabel, setSketchSourceLabel] = useState("");
  const [sketchTitle, setSketchTitle] = useState("Human sketch");
  const [sketchGoal, setSketchGoal] = useState("Improve potency while preserving developability");
  const [sketchNotes, setSketchNotes] = useState("");
  const [humanDesign, setHumanDesign] = useState<HumanDesign | null>(null);
  const [isAnnotatingHumanDesign, setIsAnnotatingHumanDesign] = useState(false);
  const [isSavingHumanDesign, setIsSavingHumanDesign] = useState(false);
  const [commercialSearchResult, setCommercialSearchResult] = useState<{
    recommendation: NextRoundRecommendation;
    result: CommercialAnalogSearch;
  } | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const scope = projectId ? { projectId } : uploadId ? { uploadId } : null;
    if (!scope) return;
    inferAssayColumns(scope)
      .then((columns) => {
        setPotencyColumn(columns.recommended_potency_column ?? "");
        setAdmetColumns(columns.recommended_admet_columns.join(", "));
      })
      .catch(() => undefined);
  }, [projectId, uploadId]);

  useEffect(() => {
    fetchCommercialCatalogs()
      .then((catalogs) => {
        setCommercialCatalogs(catalogs);
        setSelectedCatalogId((current) => current || preferredCommercialCatalog(catalogs)?.id || catalogs[0]?.id || "");
      })
      .catch(() => undefined);
  }, []);

  async function handleNextRound() {
    const scope = projectId ? { projectId } : uploadId ? { uploadId } : null;
    if (!scope) {
      setError("Upload compounds before generating next-round designs.");
      return;
    }
    setIsRecommending(true);
    setError(null);
    try {
      const response = await generateNextRoundDesign({
          ...scope,
          potencyColumn: potencyColumn.trim() || undefined,
          admetColumns: splitColumns(admetColumns),
          count: Math.max(1, Math.min(80, Math.round(recommendationCount || 24))),
          objectives: {
            improve_potency: true,
            reduce_logp: true,
            improve_solubility: true,
            improve_microsomal_stability: splitColumns(admetColumns).some((column) => /clint|clearance|hlm|mlm/i.test(column)),
          },
          constraints: {
            max_mw: 560,
            max_logp: 5.5,
            max_tpsa: 150,
            prefer_one_step_from_existing: true,
          },
        });
      setNextRound(response);
      setSelectedRoute(null);
      setCommercialSearchResult(null);
      setFeedbackBySmiles(Object.fromEntries((response.feedback ?? []).map((item) => [item.smiles, item])));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not generate next-round designs.");
    } finally {
      setIsRecommending(false);
    }
  }

  async function handleCommercialCatalogUpload(file: File | null) {
    if (!file) return;
    setIsUploadingCatalog(true);
    setError(null);
    try {
      const response = await uploadCommercialCatalog(file);
      const catalogs = await fetchCommercialCatalogs();
      setCommercialCatalogs(catalogs);
      setSelectedCatalogId(response.catalog.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not upload commercial catalog.");
    } finally {
      setIsUploadingCatalog(false);
    }
  }

  async function handleFindCommercialAnalogs(recommendation: NextRoundRecommendation) {
    setIsSearchingCommercial(true);
    setError(null);
    try {
      const result = await searchCommercialAnalogs({
        targetSmiles: recommendation.smiles,
      catalogId: selectedCatalogId || preferredCommercialCatalog(commercialCatalogs)?.id || undefined,
      minSimilarity: minCommercialSimilarity,
        limit: 24,
      });
      setCommercialSearchResult({ recommendation, result });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not search commercial analogs.");
    } finally {
      setIsSearchingCommercial(false);
    }
  }

  async function handleFeedback(recommendation: NextRoundRecommendation, feedback: DesignFeedbackValue, reason?: string) {
    if (!projectId) {
      setError("Design feedback is saved at the project level. Upload into a project before giving feedback.");
      return;
    }
    setError(null);
    try {
      const record = await submitDesignFeedback(projectId, {
        smiles: recommendation.smiles,
        feedback,
        reason: reason || (feedback === "like" ? "Strong SAR hypothesis" : "Weak SAR rationale"),
        design: recommendation as unknown as Record<string, unknown>,
      });
      setFeedbackBySmiles((current) => ({ ...current, [record.smiles]: record }));
      await handleNextRound();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save design feedback.");
    }
  }

  function handleOpenSketcher(recommendation: NextRoundRecommendation) {
    setSketchSmiles(recommendation.smiles);
    setSketchSourceSmiles(recommendation.smiles);
    setSketchSourceLabel(recommendation.transform_title ?? recommendation.name);
    setSketchTitle(`Human edit of ${recommendation.transform_title ?? recommendation.name}`);
    setSketchGoal(recommendation.property_goal ?? "Improve potency while preserving developability");
    setSketchNotes(recommendation.rationale);
    setHumanDesign(null);
  }

  async function handleAnnotateHumanDesign(nextSmiles?: string) {
    const smilesToUse = nextSmiles ?? sketchSmiles;
    setIsAnnotatingHumanDesign(true);
    setError(null);
    try {
      const design = await annotateHumanDesign({
        smiles: smilesToUse,
        sourceSmiles: sketchSourceSmiles || undefined,
        title: sketchTitle,
        propertyGoal: sketchGoal,
        notes: sketchNotes,
      });
      setHumanDesign(design);
      setSketchSmiles(design.smiles);
    } catch (err) {
      setHumanDesign(null);
      setError(err instanceof Error ? err.message : "Could not annotate the human design.");
    } finally {
      setIsAnnotatingHumanDesign(false);
    }
  }

  async function handleSaveHumanDesign(nextSmiles?: string) {
    if (!projectId) {
      setError("Human designs teach the agent at the project level. Upload into a project before saving sketch feedback.");
      return;
    }
    const smilesToUse = nextSmiles ?? sketchSmiles;
    setIsSavingHumanDesign(true);
    setError(null);
    try {
      const design =
        humanDesign ??
        (await annotateHumanDesign({
          smiles: smilesToUse,
          sourceSmiles: sketchSourceSmiles || undefined,
          title: sketchTitle,
          propertyGoal: sketchGoal,
          notes: sketchNotes,
        }));
      setHumanDesign(design);
      setSketchSmiles(design.smiles);
      const record = await submitDesignFeedback(projectId, {
        smiles: design.smiles,
        feedback: "like",
        reason: "Human-authored design saved from sketcher.",
        design: design as unknown as Record<string, unknown>,
      });
      setFeedbackBySmiles((current) => ({ ...current, [record.smiles]: record }));
      await handleNextRound();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save the human design.");
    } finally {
      setIsSavingHumanDesign(false);
    }
  }

  function handleClearSketch() {
    setSketchSmiles("");
    setSketchSourceSmiles("");
    setSketchSourceLabel("");
    setSketchTitle("Human sketch");
    setSketchGoal("Improve potency while preserving developability");
    setSketchNotes("");
    setHumanDesign(null);
  }

  async function handleDesignSpace() {
    if (!uploadId) {
      setError("Upload compounds before designing a compound space.");
      return;
    }
    setIsDesigning(true);
    setError(null);
    try {
      const normalizedTargetCount = Math.max(1000, Math.min(15000, Math.round(targetCount || 10000)));
      setTargetCount(normalizedTargetCount);
      const response = await generateDesignSpace({
        uploadId,
        targetCount: normalizedTargetCount,
        forceRefresh: forceDesignRefresh,
      });
      setDesignSpace(response);
      setSelectedCluster(response.clusters[0]?.cluster_id ?? null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not design compounds.");
    } finally {
      setIsDesigning(false);
    }
  }

  const selectedClusterSummary = useMemo(() => {
    if (!designSpace || selectedCluster === null) return null;
    return designSpace.clusters.find((cluster) => cluster.cluster_id === selectedCluster) ?? null;
  }, [designSpace, selectedCluster]);

  if (selectedRoute) {
    return <SynthesisRoutePage recommendation={selectedRoute} onBack={() => setSelectedRoute(null)} />;
  }

  return (
    <section className="page-section design-space-page">
      <div className="section-heading with-actions">
        <div>
          <p className="eyebrow">Design</p>
          <h2>MedChem design cockpit</h2>
        </div>
        <div className="design-space-controls">
          <label>
            Recommendations
            <input
              min={1}
              max={80}
              step={1}
              type="number"
              value={recommendationCount}
              onChange={(event) => setRecommendationCount(Number(event.target.value))}
            />
          </label>
          <button className="primary-button" disabled={(!uploadId && !projectId) || isRecommending} onClick={handleNextRound}>
            {isRecommending ? <Loader2 className="spin" size={16} /> : <Sparkles size={16} />}
            Recommend next round
          </button>
        </div>
      </div>

      <DesignWorkflowStrip uploadId={uploadId} projectId={projectId} designSpace={designSpace} nextRound={nextRound} humanDesign={humanDesign} />

      <div className="next-round-controls">
        <label>
          Potency column
          <input value={potencyColumn} onChange={(event) => setPotencyColumn(event.target.value)} placeholder="ic50_nm" />
        </label>
        <label>
          ADMET columns
          <input value={admetColumns} onChange={(event) => setAdmetColumns(event.target.value)} placeholder="clint, solubility" />
        </label>
      </div>

      <CommercialCatalogPanel
        catalogs={commercialCatalogs}
        isUploading={isUploadingCatalog}
        minSimilarity={minCommercialSimilarity}
        selectedCatalogId={selectedCatalogId}
        onCatalogChange={setSelectedCatalogId}
        onMinSimilarityChange={setMinCommercialSimilarity}
        onUpload={handleCommercialCatalogUpload}
      />

      {!uploadId && !projectId && <p className="status error">Upload CSV, SDF, or patent PDF compounds before designing.</p>}
      {error && <p className="status error">{error}</p>}
      <HumanSketcherPanel
        design={humanDesign}
        isAnnotating={isAnnotatingHumanDesign}
        isSaving={isSavingHumanDesign}
        projectId={projectId}
        sourceLabel={sketchSourceLabel}
        sourceSmiles={sketchSourceSmiles}
        smiles={sketchSmiles}
        title={sketchTitle}
        goal={sketchGoal}
        notes={sketchNotes}
        onAnnotate={handleAnnotateHumanDesign}
        onClear={handleClearSketch}
        onGoalChange={(value) => {
          setSketchGoal(value);
          setHumanDesign(null);
        }}
        onNotesChange={(value) => {
          setSketchNotes(value);
          setHumanDesign(null);
        }}
        onSave={handleSaveHumanDesign}
        onSmilesChange={(value) => {
          setSketchSmiles(value);
          setHumanDesign(null);
        }}
        onTitleChange={(value) => {
          setSketchTitle(value);
          setHumanDesign(null);
        }}
      />
      {nextRound ? (
        <NextRoundPanel
          design={nextRound}
          feedbackBySmiles={feedbackBySmiles}
          isSearchingCommercial={isSearchingCommercial}
          onFeedback={handleFeedback}
          onFindCommercial={handleFindCommercialAnalogs}
          onSketch={handleOpenSketcher}
          onViewRoute={setSelectedRoute}
        />
      ) : (
        <NextRoundEmpty />
      )}
      {commercialSearchResult && <CommercialAnalogResults search={commercialSearchResult} />}

      <div className="section-heading with-actions design-space-heading">
        <div>
          <p className="eyebrow">Design map</p>
          <h2>Enumerated design space</h2>
        </div>
        <div className="design-space-controls">
          <label>
            Compounds
            <input
              min={1000}
              max={15000}
              step={1000}
              type="number"
              value={targetCount}
              onChange={(event) => setTargetCount(Number(event.target.value))}
            />
          </label>
          <label className="design-refresh-toggle">
            <input
              type="checkbox"
              checked={forceDesignRefresh}
              onChange={(event) => setForceDesignRefresh(event.target.checked)}
            />
            Refresh cache
          </label>
          <button className="primary-button" disabled={!uploadId || isDesigning} onClick={handleDesignSpace}>
            {isDesigning ? <Loader2 className="spin" size={16} /> : <Sparkles size={16} />}
            Load designs
          </button>
        </div>
      </div>

      {designSpace ? (
        <>
          <DesignDecisionStrip designSpace={designSpace} selectedCluster={selectedClusterSummary} />
          <DesignLaneBoard
            clusters={designSpace.clusters}
            selectedCluster={selectedCluster}
            onSelectCluster={setSelectedCluster}
          />
          <div className="design-space-layout">
            <div className="tsne-panel">
              <div className="tsne-header">
                <div>
                  <strong>{designSpace.generated_count.toLocaleString()} designed compounds</strong>
                  <span>
                    {designSpace.cluster_count} clusters · {designSpace.projection_method} · {designCacheLabel(designSpace.metadata)}
                  </span>
                  <span>{designModelLabel(designSpace.metadata)}</span>
                </div>
                <Network size={20} />
              </div>
              <TsneMap points={designSpace.points} selectedCluster={selectedCluster} onSelectCluster={setSelectedCluster} />
            </div>

            <div className="cluster-representatives">
              {selectedClusterSummary && <ClusterFocus cluster={selectedClusterSummary} />}
              <div className="cluster-card-grid">
                {designSpace.clusters.map((cluster) => (
                  <ClusterCard
                    cluster={cluster}
                    isSelected={cluster.cluster_id === selectedCluster}
                    key={cluster.cluster_id}
                    onSelect={() => setSelectedCluster(cluster.cluster_id)}
                  />
                ))}
              </div>
            </div>
          </div>
        </>
      ) : (
        <div className="design-space-empty">
          <Sparkles size={28} />
          <strong>Generate an enumerated design library from the uploaded data.</strong>
          <span>The map will cluster designed structures and surface one representative compound per cluster.</span>
        </div>
      )}
    </section>
  );
}

function NextRoundEmpty() {
  return (
    <div className="next-round-empty">
      <Sparkles size={24} />
      <strong>Generate a prioritized make/test list from the uploaded SAR.</strong>
      <span>Recommendations include descriptor movement, medchem alerts, and synthesis feasibility.</span>
    </div>
  );
}

function DesignWorkflowStrip({
  uploadId,
  projectId,
  designSpace,
  nextRound,
  humanDesign,
}: {
  uploadId?: string;
  projectId?: string;
  designSpace: DesignSpace | null;
  nextRound: NextRoundDesign | null;
  humanDesign: HumanDesign | null;
}) {
  const hasScope = Boolean(uploadId || projectId);
  const steps = [
    {
      label: "Upload SAR",
      detail: hasScope ? "Data connected" : "Waiting for compounds",
      state: hasScope ? "done" : "active",
    },
    {
      label: "Rank next round",
      detail: nextRound ? `${nextRound.recommendations.length} candidates` : "Ready for SAR ranking",
      state: nextRound ? "done" : hasScope ? "active" : "pending",
    },
    {
      label: "Map 10k designs",
      detail: designSpace ? `${designSpace.generated_count.toLocaleString()} cached choices` : "Generate broad choices",
      state: designSpace ? "done" : uploadId ? "active" : "pending",
    },
    {
      label: "Chemist edits",
      detail: humanDesign ? "Human design captured" : "Sketch and teach the agent",
      state: humanDesign ? "done" : "pending",
    },
  ];

  return (
    <div className="design-workflow-strip" aria-label="Design workflow status">
      {steps.map((step, index) => (
        <div className={`workflow-step ${step.state}`} key={step.label}>
          <span className="workflow-index">{index + 1}</span>
          <div>
            <strong>{step.label}</strong>
            <small>{step.detail}</small>
          </div>
        </div>
      ))}
    </div>
  );
}

function DesignDecisionStrip({
  designSpace,
  selectedCluster,
}: {
  designSpace: DesignSpace;
  selectedCluster: DesignSpaceCluster | null;
}) {
  const modelSummary = modelConfidenceSummary(designSpace.metadata);
  const selectedStrategy = selectedCluster ? clusterStrategy(selectedCluster) : null;
  return (
    <div className="design-decision-strip">
      <div>
        <span>Library</span>
        <strong>{designCacheLabel(designSpace.metadata)}</strong>
        <small>{designSpace.generated_count.toLocaleString()} saved designs</small>
      </div>
      <div>
        <span>Model signal</span>
        <strong>{modelSummary.label}</strong>
        <small>{modelSummary.detail}</small>
      </div>
      <div>
        <span>Selected lane</span>
        <strong>{selectedStrategy?.label ?? "Pick a cluster"}</strong>
        <small>{selectedStrategy?.rationale ?? "Each cluster is a different make/test strategy."}</small>
      </div>
    </div>
  );
}

function DesignLaneBoard({
  clusters,
  selectedCluster,
  onSelectCluster,
}: {
  clusters: DesignSpaceCluster[];
  selectedCluster: number | null;
  onSelectCluster: (clusterId: number) => void;
}) {
  const lanes = useMemo(() => buildDesignLanes(clusters), [clusters]);
  return (
    <div className="design-lane-board" aria-label="SAR design lanes">
      {lanes.map((lane) => (
        <button
          className={lane.clusterIds.includes(selectedCluster ?? -1) ? "design-lane-card active" : "design-lane-card"}
          disabled={lane.clusterIds.length === 0}
          key={lane.id}
          onClick={() => lane.clusterIds[0] && onSelectCluster(lane.clusterIds[0])}
        >
          <span>{lane.label}</span>
          <strong>{lane.clusterIds.length} clusters</strong>
          <small>{lane.compoundCount.toLocaleString()} designs · {lane.summary}</small>
          <div className="lane-cluster-row">
            {lane.clusterIds.slice(0, 4).map((clusterId) => (
              <b key={clusterId} style={{ background: clusterColor(clusterId) }}>C{clusterId}</b>
            ))}
          </div>
        </button>
      ))}
    </div>
  );
}

function HumanSketcherPanel({
  smiles,
  sourceSmiles,
  sourceLabel,
  title,
  goal,
  notes,
  design,
  isAnnotating,
  isSaving,
  projectId,
  onSmilesChange,
  onTitleChange,
  onGoalChange,
  onNotesChange,
  onAnnotate,
  onSave,
  onClear,
}: {
  smiles: string;
  sourceSmiles: string;
  sourceLabel: string;
  title: string;
  goal: string;
  notes: string;
  design: HumanDesign | null;
  isAnnotating: boolean;
  isSaving: boolean;
  projectId?: string;
  onSmilesChange: (value: string) => void;
  onTitleChange: (value: string) => void;
  onGoalChange: (value: string) => void;
  onNotesChange: (value: string) => void;
  onAnnotate: (smiles?: string) => void;
  onSave: (smiles?: string) => void;
  onClear: () => void;
}) {
  const ketcherRef = useRef<Ketcher | null>(null);
  const [isKetcherReady, setIsKetcherReady] = useState(false);
  const canEvaluate = (smiles.trim().length > 0 || isKetcherReady) && !isAnnotating && !isSaving;

  async function syncFromDrawing() {
    if (!ketcherRef.current) return smiles;
    const drawnSmiles = (await ketcherRef.current.getSmiles()).trim();
    if (drawnSmiles) {
      onSmilesChange(drawnSmiles);
      return drawnSmiles;
    }
    return smiles;
  }

  async function handleUseDrawing() {
    const drawnSmiles = await syncFromDrawing();
    onSmilesChange(drawnSmiles);
  }

  async function handleEvaluateDrawing() {
    const drawnSmiles = await syncFromDrawing();
    onAnnotate(drawnSmiles);
  }

  async function handleSaveDrawing() {
    const drawnSmiles = await syncFromDrawing();
    onSave(drawnSmiles);
  }

  return (
    <div className="human-sketcher-panel">
      <div className="human-sketcher-header">
        <div>
          <p className="eyebrow">Human design loop</p>
          <h3>ChemDraw-style molecule sketcher</h3>
          <span>{sourceLabel ? `Editing ${sourceLabel}` : "Draw atoms and bonds directly, then save the structure as chemist preference."}</span>
        </div>
        <div className="human-sketcher-actions">
          <button className="secondary-button" disabled={!isKetcherReady} onClick={handleUseDrawing}>
            <Pencil size={16} />
            Use drawing
          </button>
          <button className="secondary-button" disabled={!canEvaluate} onClick={handleEvaluateDrawing}>
            {isAnnotating ? <Loader2 className="spin" size={16} /> : <Sparkles size={16} />}
            Evaluate
          </button>
          <button className="primary-button" disabled={!projectId || !canEvaluate} onClick={handleSaveDrawing}>
            {isSaving ? <Loader2 className="spin" size={16} /> : <Save size={16} />}
            Teach agent
          </button>
          <button className="icon-button" onClick={onClear} title="Clear sketcher">
            <Eraser size={16} />
          </button>
        </div>
      </div>

      <div className="human-sketcher-grid">
        <div className="ketcher-editor-shell">
          <KetcherStructureEditor
            smiles={smiles}
            onInit={(ketcher) => {
              ketcherRef.current = ketcher;
              setIsKetcherReady(true);
            }}
          />
        </div>

        <div className="sketch-editor">
          <label>
            Design title
            <input value={title} onChange={(event) => onTitleChange(event.target.value)} />
          </label>
          <label>
            SMILES sketch
            <textarea value={smiles} onChange={(event) => onSmilesChange(event.target.value)} placeholder="CCOc1ccc2nc(S(N)(=O)=O)sc2c1" />
          </label>
          <div className="sketch-fragment-row" aria-label="SMILES edit helpers">
            {SKETCH_SNIPPETS.map((snippet) => (
              <button type="button" key={snippet.label} onClick={() => onSmilesChange(snippet.smiles)}>
                {snippet.label}
              </button>
            ))}
          </div>
          <label>
            Design goal
            <input value={goal} onChange={(event) => onGoalChange(event.target.value)} />
          </label>
          <label>
            Chemist rationale
            <textarea value={notes} onChange={(event) => onNotesChange(event.target.value)} placeholder="Why this change should help the project" />
          </label>
          {sourceSmiles && (
            <div className="sketch-source-line">
              <span>Source</span>
              <code>{sourceSmiles}</code>
            </div>
          )}
        </div>

        <div className="sketch-readout">
          {design ? (
            <>
              <div className="sketch-status">
                <CheckCircle2 size={16} />
                <span>Canonicalized and ready to learn</span>
              </div>
              <PropertyPredictionChips predictionBundle={design.property_predictions} />
              <dl>
                <div>
                  <dt>MW</dt>
                  <dd>{formatMaybeNumber(design.predicted_descriptors.mol_weight)}</dd>
                </div>
                <div>
                  <dt>LogP</dt>
                  <dd>{formatMaybeNumber(design.predicted_descriptors.logp)}</dd>
                </div>
                <div>
                  <dt>TPSA</dt>
                  <dd>{formatMaybeNumber(design.predicted_descriptors.tpsa)}</dd>
                </div>
                <div>
                  <dt>Feasibility</dt>
                  <dd>{design.synthetic_feasibility.level}</dd>
                </div>
              </dl>
              <p>{design.expected_benefit}</p>
              <small>{design.main_risk}</small>
              <div className="sketch-decision-panel">
                <strong>{humanDesignDecision(design)}</strong>
                <span>{humanDesignFalsifier(design)}</span>
              </div>
              <DescriptorDeltaList deltas={design.descriptor_deltas} />
            </>
          ) : (
            <>
              <div className="sketch-status muted">
                <Pencil size={16} />
                <span>Evaluate to compute descriptors, alerts, synthesis risk, and learning signal.</span>
              </div>
              <p>Saved human sketches become positive project feedback, so future agent proposals are reranked toward the chemist’s preferred descriptor moves and design goals.</p>
            </>
          )}
        </div>
      </div>
    </div>
  );
}

function KetcherStructureEditor({ smiles, onInit }: { smiles: string; onInit: (ketcher: Ketcher) => void }) {
  const structServiceProvider = useMemo(() => new StandaloneStructServiceProvider(), []);
  const ketcherRef = useRef<Ketcher | null>(null);
  const lastLoadedSmiles = useRef("");

  useEffect(() => {
    const ketcher = ketcherRef.current;
    const nextSmiles = smiles.trim();
    if (!ketcher || !nextSmiles || nextSmiles === lastLoadedSmiles.current) return;
    lastLoadedSmiles.current = nextSmiles;
    ketcher.setMolecule(nextSmiles, { needZoom: true }).catch(() => undefined);
  }, [smiles]);

  return (
    <Editor
      staticResourcesUrl={import.meta.env.BASE_URL}
      structServiceProvider={structServiceProvider}
      errorHandler={() => undefined}
      onInit={(ketcher) => {
        ketcherRef.current = ketcher;
        onInit(ketcher);
        const initialSmiles = smiles.trim();
        if (initialSmiles) {
          lastLoadedSmiles.current = initialSmiles;
          ketcher.setMolecule(initialSmiles, { needZoom: true }).catch(() => undefined);
        }
      }}
    />
  );
}

function DescriptorDeltaList({ deltas }: { deltas: HumanDesign["descriptor_deltas"] }) {
  const entries = ["mol_weight", "logp", "tpsa", "hbd", "hba", "rotatable_bonds"]
    .map((key) => [key, deltas[key]] as const)
    .filter(([, value]) => value !== null && value !== undefined && value !== "");
  if (entries.length === 0) {
    return null;
  }
  return (
    <div className="descriptor-delta-list">
      {entries.slice(0, 6).map(([key, value]) => (
        <span className={Number(value) <= 0 ? "delta-down" : "delta-up"} key={key}>
          {shortDescriptorLabel(key)} {formatSignedDelta(value)}
        </span>
      ))}
    </div>
  );
}

function NextRoundPanel({
  design,
  feedbackBySmiles,
  isSearchingCommercial,
  onFeedback,
  onFindCommercial,
  onSketch,
  onViewRoute,
}: {
  design: NextRoundDesign;
  feedbackBySmiles: Record<string, DesignFeedbackRecord>;
  isSearchingCommercial: boolean;
  onFeedback: (recommendation: NextRoundRecommendation, feedback: DesignFeedbackValue, reason?: string) => void;
  onFindCommercial: (recommendation: NextRoundRecommendation) => void;
  onSketch: (recommendation: NextRoundRecommendation) => void;
  onViewRoute: (recommendation: NextRoundRecommendation) => void;
}) {
  const [view, setView] = useState<RecommendationView>("balanced");
  const visibleRecommendations = useMemo(() => recommendationView(design.recommendations, view), [design.recommendations, view]);
  const counts = useMemo(() => recommendationCounts(design.recommendations), [design.recommendations]);

  return (
    <div className="next-round-panel">
      <div className="next-round-header">
        <div>
          <strong>{design.recommendations.length} recommended analogs</strong>
          <span>
            {design.potency_column ?? "No potency endpoint"} · {String(design.metadata.generated_candidate_count ?? 0)} candidates scored ·{" "}
            {String(design.metadata.preference_feedback_count ?? 0)} feedback signals
          </span>
        </div>
      </div>
      <div className="recommendation-viewbar" aria-label="Recommendation views">
        <button className={view === "balanced" ? "active" : ""} onClick={() => setView("balanced")}>
          <Network size={15} />
          Balanced
          <span>{design.recommendations.length}</span>
        </button>
        <button className={view === "top" ? "active" : ""} onClick={() => setView("top")}>
          <Sparkles size={15} />
          Top score
          <span>{design.recommendations.length}</span>
        </button>
        <button className={view === "easy" ? "active" : ""} onClick={() => setView("easy")}>
          <FlaskConical size={15} />
          Easy make
          <span>{counts.easy}</span>
        </button>
        <button className={view === "low-risk" ? "active" : ""} onClick={() => setView("low-risk")}>
          <CheckCircle2 size={15} />
          Low risk
          <span>{counts.lowRisk}</span>
        </button>
        <button className={view === "all" ? "active" : ""} onClick={() => setView("all")}>
          All
          <span>{design.recommendations.length}</span>
        </button>
      </div>
      <div className="recommendation-view-summary">
        Showing {visibleRecommendations.length} designs from the {formatStrategyLabel(design.metadata.selection_strategy)} selector.
      </div>
      <div className="recommendation-grid">
        {visibleRecommendations.map((recommendation) => (
          <RecommendationCard
            feedback={feedbackBySmiles[recommendation.smiles]?.feedback}
            isSearchingCommercial={isSearchingCommercial}
            onFeedback={onFeedback}
            onFindCommercial={onFindCommercial}
            onSketch={onSketch}
            onViewRoute={onViewRoute}
            recommendation={recommendation}
            key={recommendation.smiles}
          />
        ))}
      </div>
    </div>
  );
}

function RecommendationCard({
  recommendation,
  feedback,
  isSearchingCommercial,
  onFeedback,
  onFindCommercial,
  onSketch,
  onViewRoute,
}: {
  recommendation: NextRoundRecommendation;
  feedback?: string;
  isSearchingCommercial: boolean;
  onFeedback: (recommendation: NextRoundRecommendation, feedback: DesignFeedbackValue, reason?: string) => void;
  onFindCommercial: (recommendation: NextRoundRecommendation) => void;
  onSketch: (recommendation: NextRoundRecommendation) => void;
  onViewRoute: (recommendation: NextRoundRecommendation) => void;
}) {
  const alert = recommendation.alerts[0];
  const feasibility = recommendation.synthetic_feasibility;
  const [feedbackReason, setFeedbackReason] = useState(defaultFeedbackReason(recommendation));
  return (
    <article className={`recommendation-card priority-${recommendation.priority}`}>
      <div className="recommendation-topline">
        <span>{recommendation.priority}</span>
        <strong>{(recommendation.quality_score ?? recommendation.score).toFixed(1)}</strong>
      </div>
      <div className="quality-line">
        <span>{bucketLabel(recommendation.selection_bucket)}</span>
        <small>rank {recommendation.score.toFixed(1)}</small>
      </div>
      {recommendation.preference_adjustment !== 0 && (
        <div className={recommendation.preference_adjustment > 0 ? "preference-chip positive" : "preference-chip negative"}>
          {recommendation.preference_adjustment > 0 ? "+" : ""}
          {recommendation.preference_adjustment.toFixed(1)} preference
        </div>
      )}
      <img src={analogStructureUrl(recommendation.smiles)} alt={recommendation.name} />
      <h3>{recommendation.transform_title ?? recommendation.name}</h3>
      <p>{recommendation.expected_benefit}</p>
      <LabMeetingBrief recommendation={recommendation} />
      {recommendation.selection_reasons.length > 0 && (
        <div className="selection-reason-row">
          {recommendation.selection_reasons.slice(0, 3).map((reason) => (
            <span key={reason}>{reason}</span>
          ))}
        </div>
      )}
      <div className="feasibility-line">
        {feasibility.level === "easy" ? <CheckCircle2 size={15} /> : <AlertTriangle size={15} />}
        <span>
          {feasibility.level} synthesis · {Math.round(feasibility.score * 100)}%
        </span>
      </div>
      {recommendation.property_predictions && <PropertyPredictionChips predictionBundle={recommendation.property_predictions} />}
      <button className="route-link-button" onClick={() => onViewRoute(recommendation)} title="Open full synthesis route">
        <FlaskConical size={15} />
        View synthesis route
      </button>
      <button className="route-link-button sketch-variant-button" onClick={() => onSketch(recommendation)} title="Load this molecule in the human sketcher">
        <Pencil size={15} />
        Sketch variant
      </button>
      <button className="route-link-button commercial-search-button" disabled={isSearchingCommercial} onClick={() => onFindCommercial(recommendation)} title="Find high-similarity Enamine REAL analogs">
        {isSearchingCommercial ? <Loader2 className="spin" size={15} /> : <ShoppingCart size={15} />}
        Enamine REAL analogs
      </button>
      <small>{alert ? alert.message : recommendation.main_risk}</small>
      <label className="feedback-reason-select">
        Feedback reason
        <select value={feedbackReason} onChange={(event) => setFeedbackReason(event.target.value)}>
          {[...FEEDBACK_REASONS.like, ...FEEDBACK_REASONS.dislike].map((reason) => (
            <option key={reason} value={reason}>{reason}</option>
          ))}
        </select>
      </label>
      <div className="feedback-row" aria-label="Design feedback">
        <button className={feedback === "like" ? "active" : ""} onClick={() => onFeedback(recommendation, "like", feedbackReason)} title="Like this design">
          <ThumbsUp size={15} />
          Like
        </button>
        <button className={feedback === "dislike" ? "active dislike" : "dislike"} onClick={() => onFeedback(recommendation, "dislike", feedbackReason)} title="Dislike this design">
          <ThumbsDown size={15} />
          Dislike
        </button>
      </div>
      <details>
        <summary>Rationale</summary>
        <p>{recommendation.rationale}</p>
        {recommendation.preference_reasons.length > 0 && (
          <ul className="preference-reasons">
            {recommendation.preference_reasons.map((reason) => (
              <li key={reason}>{reason}</li>
            ))}
          </ul>
        )}
        <code>{recommendation.smiles}</code>
      </details>
    </article>
  );
}

function LabMeetingBrief({ recommendation }: { recommendation: NextRoundRecommendation }) {
  const route = makeDecisionLabel(recommendation);
  return (
    <div className="lab-brief">
      <div>
        <span>Hypothesis</span>
        <p>{recommendation.rationale}</p>
      </div>
      <div className="lab-brief-grid">
        <span>{route}</span>
        <span>{recommendation.property_predictions.overall_level} property risk</span>
        <span>{falsificationReadout(recommendation)}</span>
      </div>
    </div>
  );
}

function recommendationView(recommendations: NextRoundRecommendation[], view: RecommendationView) {
  if (view === "top") {
    return [...recommendations].sort((left, right) => right.score - left.score);
  }
  if (view === "easy") {
    return recommendations
      .filter((recommendation) => recommendation.synthetic_feasibility.level === "easy")
      .sort((left, right) => (right.quality_score ?? right.score) - (left.quality_score ?? left.score));
  }
  if (view === "low-risk") {
    return recommendations
      .filter((recommendation) => !hasMajorAlert(recommendation) && recommendation.property_predictions.overall_level !== "risk")
      .sort((left, right) => (right.quality_score ?? right.score) - (left.quality_score ?? left.score));
  }
  if (view === "all") {
    return [...recommendations].sort((left, right) => (right.quality_score ?? right.score) - (left.quality_score ?? left.score));
  }
  return recommendations;
}

function recommendationCounts(recommendations: NextRoundRecommendation[]) {
  return {
    easy: recommendations.filter((recommendation) => recommendation.synthetic_feasibility.level === "easy").length,
    lowRisk: recommendations.filter((recommendation) => !hasMajorAlert(recommendation) && recommendation.property_predictions.overall_level !== "risk").length,
  };
}

function defaultFeedbackReason(recommendation: NextRoundRecommendation) {
  if (recommendation.synthetic_feasibility.level === "hard") return "Synthetic pain";
  if (recommendation.alerts.some((alert) => alert.severity === "high" || alert.severity === "medium")) return "Liability motif";
  if (recommendation.property_predictions.overall_level === "risk") return "Permeability risk";
  if (recommendation.selection_bucket === "feedback_match") return "Good make/test candidate";
  return "Strong SAR hypothesis";
}

function makeDecisionLabel(recommendation: NextRoundRecommendation) {
  if (recommendation.synthetic_feasibility.level === "easy" && recommendation.retrosynthesis_route.confidence !== "low") {
    return "Make now";
  }
  if (recommendation.synthetic_feasibility.level === "hard" || recommendation.retrosynthesis_route.confidence === "low") {
    return "Needs route review";
  }
  if (recommendation.property_predictions.overall_level === "risk" || hasMajorAlert(recommendation)) {
    return "Make only if SAR-critical";
  }
  return "Good backup";
}

function falsificationReadout(recommendation: NextRoundRecommendation) {
  const admetRisk = recommendation.property_predictions.plugins.find((plugin) => plugin.level === "risk");
  if (admetRisk) return `Check ${admetRisk.family}`;
  if (/potency|ic50|ec50|ki/i.test(recommendation.property_goal ?? "")) return "Potency shift";
  if (/solubility|logp|tpsa|polar/i.test(`${recommendation.property_goal ?? ""} ${recommendation.expected_benefit}`)) return "Solubility / permeability";
  return "Matched assay readout";
}

function humanDesignDecision(design: HumanDesign) {
  if (design.synthetic_feasibility.level === "easy" && design.retrosynthesis_route.confidence !== "low" && design.property_predictions.overall_level !== "risk") {
    return "Make now if the SAR hypothesis matters";
  }
  if (design.synthetic_feasibility.level === "hard" || design.retrosynthesis_route.confidence === "low") {
    return "Route review before synthesis";
  }
  if (design.property_predictions.overall_level === "risk" || design.alerts.some((alert) => alert.severity === "high")) {
    return "Use as hypothesis only";
  }
  return "Good chemist-authored backup";
}

function humanDesignFalsifier(design: HumanDesign) {
  const riskyPlugin = design.property_predictions.plugins.find((plugin) => plugin.level === "risk");
  if (riskyPlugin) return `Falsify with ${riskyPlugin.family} readout plus potency.`;
  if (Number(design.descriptor_deltas.logp) < 0) return "Falsify if potency drops more than the property gain justifies.";
  if (Number(design.descriptor_deltas.tpsa) > 0) return "Falsify with permeability or cellular potency loss.";
  return "Falsify with the nearest matched assay pair.";
}

function hasMajorAlert(recommendation: NextRoundRecommendation) {
  return recommendation.alerts.some((alert) => alert.severity === "high" || alert.severity === "medium");
}

function bucketLabel(bucket: string | null) {
  if (bucket === "easy_make") return "Easy make";
  if (bucket === "low_risk") return "Low risk";
  if (bucket === "property_gain") return "Property gain";
  if (bucket === "feedback_match") return "Feedback match";
  if (bucket === "exploratory") return "Exploratory";
  return "Balanced";
}

function formatStrategyLabel(value: unknown) {
  if (value === "balanced_quality_diversity") return "balanced quality and diversity";
  return String(value || "ranked");
}

function CommercialCatalogPanel({
  catalogs,
  isUploading,
  minSimilarity,
  selectedCatalogId,
  onCatalogChange,
  onMinSimilarityChange,
  onUpload,
}: {
  catalogs: CommercialCatalog[];
  isUploading: boolean;
  minSimilarity: number;
  selectedCatalogId: string;
  onCatalogChange: (catalogId: string) => void;
  onMinSimilarityChange: (value: number) => void;
  onUpload: (file: File | null) => void;
}) {
  return (
    <div className="commercial-catalog-panel">
      <div>
        <p className="eyebrow">Commercial analogs</p>
        <strong>Search high-similarity Enamine REAL analogs</strong>
        <span>Upload Enamine REAL `.cxsmiles`, `.cxsmiles.bz2`, `.smi`, `.txt`, CSV, or SDF files. Default threshold is 0.70 Tanimoto.</span>
      </div>
      <div className="commercial-controls">
        <label className="catalog-upload-button">
          {isUploading ? <Loader2 className="spin" size={16} /> : <ShoppingCart size={16} />}
          Upload REAL
          <input accept=".csv,.sdf,.cxsmiles,.smi,.smiles,.txt,.gz,.bz2" disabled={isUploading} hidden type="file" onChange={(event) => onUpload(event.target.files?.[0] ?? null)} />
        </label>
        <label>
          Catalog
          <select value={selectedCatalogId} onChange={(event) => onCatalogChange(event.target.value)}>
            <option value="">Best Enamine REAL catalog</option>
            {catalogs.map((catalog) => (
              <option value={catalog.id} key={catalog.id}>
                {catalog.filename} ({catalog.compound_count.toLocaleString()})
              </option>
            ))}
          </select>
        </label>
        <label>
          Min similarity
          <input
            max={0.95}
            min={0.5}
            step={0.05}
            type="number"
            value={minSimilarity}
            onChange={(event) => onMinSimilarityChange(Number(event.target.value))}
          />
        </label>
      </div>
    </div>
  );
}

function CommercialAnalogResults({
  search,
}: {
  search: {
    recommendation: NextRoundRecommendation;
    result: CommercialAnalogSearch;
  };
}) {
  return (
    <div className="commercial-results-panel">
      <div className="commercial-results-header">
        <div>
          <p className="eyebrow">Enamine REAL analog hits</p>
          <h3>{search.recommendation.transform_title ?? search.recommendation.name}</h3>
          <span>
            {search.result.hits.length} high-similarity hits from {search.result.searched_count.toLocaleString()} Enamine REAL compounds · min similarity{" "}
            {search.result.min_similarity.toFixed(2)}
          </span>
        </div>
        <Search size={22} />
      </div>
      {search.result.hits.length ? (
        <div className="commercial-hit-grid">
          {search.result.hits.map((hit) => (
            <article className="commercial-hit-card" key={`${hit.catalog_id}-${hit.compound_id}`}>
              <div className="commercial-hit-topline">
                <strong>{Math.round(hit.similarity * 100)}%</strong>
                <span>{hit.availability}</span>
              </div>
              <img src={analogStructureUrl(hit.smiles)} alt={hit.name ?? hit.availability} />
              <h4>{hit.name ?? hit.catalog_number ?? `Catalog compound ${hit.compound_id}`}</h4>
              <p>{hit.rationale}</p>
              <dl>
                <div>
                  <dt>MW</dt>
                  <dd>{formatMaybeNumber(hit.properties.mol_weight)}</dd>
                </div>
                <div>
                  <dt>LogP</dt>
                  <dd>{formatMaybeNumber(hit.properties.logp)}</dd>
                </div>
                <div>
                  <dt>TPSA</dt>
                  <dd>{formatMaybeNumber(hit.properties.tpsa)}</dd>
                </div>
              </dl>
              <code>{hit.smiles}</code>
            </article>
          ))}
        </div>
      ) : (
        <p className="status">No commercial analogs met the current similarity threshold.</p>
      )}
    </div>
  );
}

function SynthesisRoutePage({ recommendation, onBack }: { recommendation: NextRoundRecommendation; onBack: () => void }) {
  const route = recommendation.retrosynthesis_route;
  return (
    <section className="page-section synthesis-route-page">
      <button className="secondary-button route-back-button" onClick={onBack}>
        <ArrowLeft size={16} />
        Back to designs
      </button>

      <div className="section-heading route-page-heading">
        <div>
          <p className="eyebrow">Synthesis route</p>
          <h2>{recommendation.transform_title ?? recommendation.name}</h2>
          <span>
            {route.route_type} · {route.confidence} confidence · {recommendation.synthetic_feasibility.level} synthesis
          </span>
        </div>
      </div>

      <div className="route-overview">
        <div>
          <strong>Route summary</strong>
          <p>{route.summary}</p>
        </div>
        <div>
          <strong>Chemist note</strong>
          <p>{route.chemist_note}</p>
        </div>
      </div>

      {recommendation.property_predictions && <PropertyPredictionPanel predictionBundle={recommendation.property_predictions} />}

      <div className="synthesis-path" aria-label="Full synthesis path">
        {route.path_nodes.map((node, index) => (
          <div className="scheme-fragment" key={node.id}>
            <div className={`scheme-molecule scheme-molecule-${node.role}`}>
              {node.smiles ? (
                <img src={analogStructureUrl(node.smiles)} alt={node.label} />
              ) : (
                <div className="missing-structure">Project intermediate</div>
              )}
              <span>{node.label}</span>
            </div>
            {index < route.path_nodes.length - 1 && (
              <div className="scheme-arrow" aria-label={`Step ${index + 1}`}>
                <div className="scheme-reagent">
                  {route.steps[index]?.reagent_smiles.length ? (
                    <div className="scheme-reagent-structures">
                      {route.steps[index].reagent_smiles.map((smiles) => (
                        <img src={analogStructureUrl(smiles)} alt={smiles} key={smiles} />
                      ))}
                    </div>
                  ) : null}
                  <span>{schemeReagent(route.steps[index])}</span>
                </div>
                <div className="scheme-arrow-line">
                  <ArrowRight size={32} />
                </div>
                <div className="scheme-conditions">{schemeConditions(route.steps[index])}</div>
              </div>
            )}
          </div>
        ))}
      </div>

      <div className="route-detail-grid">
        <div className="route-step-panel">
          <h3>Step plan</h3>
          <ol className="route-steps full-route-steps">
            {route.steps.map((step) => (
              <li key={`${step.order}-${step.title}`}>
                <div className="route-step-header">
                  <strong>
                    {step.order}. {step.title}
                  </strong>
                  <span>{step.disconnection}</span>
                </div>
                <p>{step.operation}</p>
                <small>{step.conditions}</small>
                <em>{step.rationale}</em>
              </li>
            ))}
          </ol>
        </div>

        <div className="route-step-panel">
          <h3>Route risks</h3>
          <ul className="route-risks">
            {route.route_risks.map((risk) => (
              <li key={risk}>{risk}</li>
            ))}
          </ul>
          <h3>Starting materials</h3>
          <div className="route-materials">
            {route.starting_materials.map((material) => (
              <code key={material}>{material}</code>
            ))}
          </div>
        </div>
      </div>
    </section>
  );
}

function PropertyPredictionChips({ predictionBundle }: { predictionBundle: NextRoundRecommendation["property_predictions"] }) {
  const plugins = predictionBundle.plugins.filter((plugin) => ["solubility", "permeability", "metabolism", "safety", "liability"].includes(plugin.family));
  return (
    <div className="prediction-chip-row" aria-label="Open-source property predictions">
      {plugins.slice(0, 4).map((plugin) => (
        <span className={`prediction-chip prediction-${plugin.level}`} key={plugin.id} title={plugin.rationale}>
          {plugin.name}: {formatPredictionValue(plugin)}
        </span>
      ))}
    </div>
  );
}

function PropertyPredictionPanel({ predictionBundle }: { predictionBundle: NextRoundRecommendation["property_predictions"] }) {
  return (
    <div className={`prediction-panel prediction-panel-${predictionBundle.overall_level}`}>
      <div className="prediction-panel-header">
        <div>
          <strong>Open-source property predictions</strong>
          <span>{predictionBundle.source}</span>
        </div>
        <span>{predictionBundle.overall_level}</span>
      </div>
      <div className="prediction-grid">
        {predictionBundle.plugins.map((plugin) => (
          <div className={`prediction-card prediction-${plugin.level}`} key={plugin.id}>
            <div>
              <strong>{plugin.name}</strong>
              <span>{plugin.family}</span>
            </div>
            <b>{formatPredictionValue(plugin)}</b>
            <p>{plugin.rationale}</p>
            {plugin.evidence.length > 0 && (
              <ul>
                {plugin.evidence.slice(0, 4).map((evidence) => (
                  <li key={evidence}>{evidence}</li>
                ))}
              </ul>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

function formatPredictionValue(plugin: NextRoundRecommendation["property_predictions"]["plugins"][number]) {
  const value = typeof plugin.value === "number" ? plugin.value.toString() : plugin.value;
  return plugin.unit ? `${value} ${plugin.unit}` : value;
}

function schemeReagent(step: NextRoundRecommendation["retrosynthesis_route"]["steps"][number] | undefined) {
  if (!step) return "Transform";
  return compactSchemeText(step.title.replace(/^Prepare /, "").replace(/^Install /, ""));
}

function schemeConditions(step: NextRoundRecommendation["retrosynthesis_route"]["steps"][number] | undefined) {
  if (!step) return "";
  return compactSchemeText(step.conditions);
}

function compactSchemeText(value: string) {
  const firstClause = value.split(/[.;]/)[0]?.trim() || value;
  return firstClause.length > 76 ? `${firstClause.slice(0, 73)}...` : firstClause;
}

function formatMaybeNumber(value: number | string | null | undefined) {
  if (value === null || value === undefined || value === "") return "-";
  const numeric = Number(value);
  return Number.isFinite(numeric) ? numeric.toFixed(2) : String(value);
}

function formatSignedDelta(value: number | string | null | undefined) {
  const numeric = Number(value);
  if (!Number.isFinite(numeric)) return String(value ?? "-");
  if (numeric === 0) return "+0";
  return `${numeric > 0 ? "+" : ""}${numeric.toFixed(Math.abs(numeric) >= 10 ? 1 : 2)}`;
}

function shortDescriptorLabel(value: string) {
  if (value === "mol_weight") return "MW";
  if (value === "rotatable_bonds") return "RotB";
  return value.toUpperCase();
}

function preferredCommercialCatalog(catalogs: CommercialCatalog[]) {
  return catalogs.find((catalog) => catalog.source_type === "enamine_real" || /enamine|real/i.test(catalog.filename));
}

function TsneMap({
  points,
  selectedCluster,
  onSelectCluster,
}: {
  points: DesignSpacePoint[];
  selectedCluster: number | null;
  onSelectCluster: (clusterId: number) => void;
}) {
  const viewPoints = useMemo(() => normalizePoints(points), [points]);

  return (
    <svg className="tsne-map" viewBox="0 0 1000 680" role="img" aria-label="t-SNE compound design clusters">
      <rect className="tsne-frame" x="1" y="1" width="998" height="678" rx="8" />
      {viewPoints.map((point) => {
        const selected = selectedCluster === null || selectedCluster === point.cluster_id;
        return (
          <circle
            className={selected ? "tsne-point selected" : "tsne-point"}
            cx={point.screenX}
            cy={point.screenY}
            fill={clusterColor(point.cluster_id)}
            key={point.id}
            onClick={() => onSelectCluster(point.cluster_id)}
            r={selected ? 3.6 : 2.2}
          >
            <title>{`${point.name} · C${point.cluster_id} · score ${point.score}`}</title>
          </circle>
        );
      })}
    </svg>
  );
}

function ClusterFocus({ cluster }: { cluster: DesignSpaceCluster }) {
  const representative = cluster.representative;
  const strategy = clusterStrategy(cluster);
  const makeability = makeabilitySignal(representative);
  return (
    <div className="cluster-focus">
      <img src={analogStructureUrl(representative.smiles)} alt={`Cluster ${cluster.cluster_id} representative`} />
      <div>
        <p className="eyebrow">Selected cluster</p>
        <h3>C{cluster.cluster_id}</h3>
        <div className="cluster-signal-row">
          <span>{strategy.label}</span>
          <span>{makeability.label}</span>
        </div>
        <span>
          {cluster.size.toLocaleString()} compounds · avg score {cluster.avg_score}
        </span>
        <p className="cluster-rationale">{strategy.rationale}</p>
        <PredictionList predictions={representative.model_predictions} />
        <code>{representative.smiles}</code>
      </div>
    </div>
  );
}

function ClusterCard({
  cluster,
  isSelected,
  onSelect,
}: {
  cluster: DesignSpaceCluster;
  isSelected: boolean;
  onSelect: () => void;
}) {
  const representative = cluster.representative;
  const strategy = clusterStrategy(cluster);
  return (
    <button className={isSelected ? "cluster-card selected" : "cluster-card"} onClick={onSelect}>
      <span className="cluster-swatch" style={{ background: clusterColor(cluster.cluster_id) }} />
      <img src={analogStructureUrl(representative.smiles)} alt={`Representative for cluster ${cluster.cluster_id}`} />
      <strong>C{cluster.cluster_id}</strong>
      <span className="cluster-strategy">{strategy.label}</span>
      <small>
        {cluster.size.toLocaleString()} cmpds · score {cluster.avg_score}
      </small>
      <PredictionList predictions={representative.model_predictions} compact />
    </button>
  );
}

function PredictionList({
  predictions,
  compact = false,
}: {
  predictions?: DesignSpacePoint["model_predictions"];
  compact?: boolean;
}) {
  const entries = Object.entries(predictions ?? {}).slice(0, compact ? 2 : 4);
  if (entries.length === 0) {
    return null;
  }
  return (
    <div className={compact ? "prediction-list compact" : "prediction-list"}>
      {entries.map(([column, prediction]) => (
        <span key={column}>
          {compact ? shortLabel(column) : column}: <strong>{formatRfPredictionValue(prediction.value)}</strong>
          {!compact && <em>{predictionConfidenceLabel(prediction.training_rows)}</em>}
        </span>
      ))}
    </div>
  );
}

function predictionConfidenceLabel(trainingRows: number) {
  if (trainingRows >= 50) return "trained";
  if (trainingRows >= 20) return "directional";
  return "early";
}

function designCacheLabel(metadata: Record<string, unknown>) {
  return metadata.cache_status === "hit" ? "cached library" : "saved library";
}

function designModelLabel(metadata: Record<string, unknown>) {
  const modelMetadata = metadata.model_predictions as { trained?: unknown[]; skipped?: unknown[] } | undefined;
  const trainedCount = Array.isArray(modelMetadata?.trained) ? modelMetadata.trained.length : 0;
  if (trainedCount > 0) {
    return `${trainedCount} RF model${trainedCount === 1 ? "" : "s"} trained · checkpoints saved`;
  }
  const skippedCount = Array.isArray(modelMetadata?.skipped) ? modelMetadata.skipped.length : 0;
  return skippedCount > 0 ? "RF training skipped for this upload" : "RF model status pending";
}

function modelConfidenceSummary(metadata: Record<string, unknown>) {
  const modelMetadata = metadata.model_predictions as { trained?: Array<Record<string, unknown>>; skipped?: unknown[] } | undefined;
  const trained = Array.isArray(modelMetadata?.trained) ? modelMetadata.trained : [];
  if (trained.length === 0) {
    return {
      label: "No RF model",
      detail: Array.isArray(modelMetadata?.skipped) && modelMetadata.skipped.length > 0 ? "Need more numeric SAR rows" : "Awaiting assay columns",
    };
  }
  const rows = trained
    .map((item) => Number(item.training_rows))
    .filter((value) => Number.isFinite(value));
  const minRows = rows.length ? Math.min(...rows) : 0;
  if (minRows >= 50) {
    return { label: "High-confidence RF", detail: `${trained.length} endpoints · ${minRows}+ rows` };
  }
  if (minRows >= 20) {
    return { label: "Useful RF signal", detail: `${trained.length} endpoints · ${minRows}+ rows` };
  }
  return { label: "Early RF signal", detail: `${trained.length} endpoints · ${minRows || "few"} rows` };
}

function buildDesignLanes(clusters: DesignSpaceCluster[]) {
  const laneSeeds = [
    { id: "potency", label: "Potency exploration", summary: "high-score representatives" },
    { id: "solubility", label: "Solubility rescue", summary: "lower LogP / higher polarity" },
    { id: "clearance", label: "Clearance reduction", summary: "balanced size and lipophilicity" },
    { id: "low-risk", label: "Low-risk fast follows", summary: "compact make/test analogs" },
    { id: "polar", label: "Polar vector scan", summary: "TPSA and H-bond movement" },
    { id: "diverse", label: "Diverse choices", summary: "large exploratory reservoirs" },
  ].map((lane) => ({ ...lane, clusterIds: [] as number[], compoundCount: 0 }));

  clusters.forEach((cluster) => {
    const point = cluster.representative;
    const props = point.properties ?? {};
    const logp = Number(props.logp);
    const tpsa = Number(props.tpsa);
    const mw = Number(props.mol_weight);
    const hbd = Number(props.hbd);
    const laneId =
      point.score >= 72 && Object.keys(point.model_predictions ?? {}).length > 0
        ? "potency"
        : Number.isFinite(logp) && logp <= 2.6 && Number.isFinite(tpsa) && tpsa >= 75
          ? "solubility"
          : Number.isFinite(logp) && logp <= 3.8 && Number.isFinite(mw) && mw <= 500
            ? "clearance"
            : Number.isFinite(mw) && mw <= 430 && point.score >= 62
              ? "low-risk"
              : Number.isFinite(tpsa) && tpsa >= 95 || Number.isFinite(hbd) && hbd >= 2
                ? "polar"
                : "diverse";
    const lane = laneSeeds.find((item) => item.id === laneId) ?? laneSeeds[laneSeeds.length - 1];
    lane.clusterIds.push(cluster.cluster_id);
    lane.compoundCount += cluster.size;
  });

  return laneSeeds.filter((lane) => lane.clusterIds.length > 0);
}

function clusterStrategy(cluster: DesignSpaceCluster) {
  const point = cluster.representative;
  const props = point.properties ?? {};
  const logp = Number(props.logp);
  const tpsa = Number(props.tpsa);
  const mw = Number(props.mol_weight);
  const hasPredictions = Object.keys(point.model_predictions ?? {}).length > 0;

  if (hasPredictions && point.score >= 70) {
    return {
      label: "Model-prioritized SAR bet",
      rationale: "RF predictions and property score both point to a promising make/test lane.",
    };
  }
  if (Number.isFinite(logp) && logp <= 2.4 && Number.isFinite(tpsa) && tpsa >= 80) {
    return {
      label: "Solubility rescue lane",
      rationale: "Lower lipophilicity and added polarity make this cluster useful for developability pressure.",
    };
  }
  if (Number.isFinite(logp) && logp >= 4.8) {
    return {
      label: "Hydrophobic potency probe",
      rationale: "This lane explores lipophilic binding vectors, with ADMET risk to watch closely.",
    };
  }
  if (Number.isFinite(mw) && mw <= 430 && point.score >= 65) {
    return {
      label: "Low-risk analog family",
      rationale: "Compact representatives and balanced descriptors make this a practical chemistry lane.",
    };
  }
  if (cluster.size >= 500) {
    return {
      label: "Diverse choice reservoir",
      rationale: "A large family gives chemists many nearby structures to choose from without regenerating.",
    };
  }
  return {
    label: "Balanced exploration lane",
    rationale: "This cluster preserves descriptor balance while opening a distinct SAR neighborhood.",
  };
}

function makeabilitySignal(point: DesignSpacePoint) {
  const props = point.properties ?? {};
  const mw = Number(props.mol_weight);
  const rotatable = Number(props.rotatable_bonds);
  const hbd = Number(props.hbd);
  if (Number.isFinite(mw) && mw <= 520 && Number.isFinite(rotatable) && rotatable <= 7 && Number.isFinite(hbd) && hbd <= 4) {
    return { label: "Easy make/test" };
  }
  if (Number.isFinite(rotatable) && rotatable > 10) {
    return { label: "Route review" };
  }
  return { label: "Chemist review" };
}

function formatRfPredictionValue(value: number) {
  return Number.isFinite(value) ? value.toLocaleString(undefined, { maximumFractionDigits: 3 }) : "n/a";
}

function shortLabel(value: string) {
  return value.length > 14 ? `${value.slice(0, 12)}...` : value;
}

function normalizePoints(points: DesignSpacePoint[]) {
  const xs = points.map((point) => point.x);
  const ys = points.map((point) => point.y);
  const minX = Math.min(...xs);
  const maxX = Math.max(...xs);
  const minY = Math.min(...ys);
  const maxY = Math.max(...ys);
  const width = maxX - minX || 1;
  const height = maxY - minY || 1;

  return points.map((point) => ({
    ...point,
    screenX: 36 + ((point.x - minX) / width) * 928,
    screenY: 36 + (1 - (point.y - minY) / height) * 608,
  }));
}

function clusterColor(clusterId: number) {
  return CLUSTER_COLORS[(clusterId - 1) % CLUSTER_COLORS.length];
}

function splitColumns(value: string) {
  return value
    .split(",")
    .map((column) => column.trim())
    .filter(Boolean);
}
