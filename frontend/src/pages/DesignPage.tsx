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
  X,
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
  fetchRetrosynthesisRoute,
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
type AgentBriefTone = "blocked" | "ready" | "review" | "library" | "learned";
type DesignPageMode = "design" | "enumerate";

interface DesignPageProps {
  uploadId?: string;
  projectId?: string;
  mode?: DesignPageMode;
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

const ENUMERATION_REACTIONS = [
  {
    id: "amide",
    label: "Amide / ester coupling",
    reaction: "acid vector + amine or alcohol block",
    matchers: ["amide", "ester", "c(=o)", "amide_acid_bioisostere"],
  },
  {
    id: "sulfonamide",
    label: "Sulfonamide formation",
    reaction: "sulfonyl vector + amine block",
    matchers: ["sulfonamide", "sulfonyl"],
  },
  {
    id: "aryl",
    label: "Aryl cross-coupling",
    reaction: "aryl vector + aryl or heteroaryl block",
    matchers: ["aryl", "heteroaryl", "cross-coupling"],
  },
  {
    id: "amination",
    label: "Amination",
    reaction: "aryl or alkyl vector + amine block",
    matchers: ["amination", "basic", "amine"],
  },
  {
    id: "ether",
    label: "Ether / polar capping",
    reaction: "heteroatom vector + polar block",
    matchers: ["ether", "polar", "capping"],
  },
  {
    id: "sp3",
    label: "sp3 ring append",
    reaction: "exit vector + saturated ring block",
    matchers: ["sp3", "saturated"],
  },
  {
    id: "double",
    label: "Double-vector diversification",
    reaction: "two reaction handles on one scaffold",
    matchers: ["double", "two-step"],
  },
];

export function DesignPage({ uploadId, projectId, mode = "design" }: DesignPageProps) {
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
  const [isLoadingRoute, setIsLoadingRoute] = useState(false);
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
  const [isSketcherOpen, setIsSketcherOpen] = useState(false);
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
    const excludeSmiles = nextRound?.recommendations.map((recommendation) => recommendation.smiles) ?? [];
    setNextRound(null);
    setSelectedRoute(null);
    setCommercialSearchResult(null);
    try {
      const refreshToken = `${Date.now()}-${Math.random().toString(36).slice(2)}`;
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
          refreshToken,
          routeDetail: "preview",
          excludeSmiles,
        });
      setNextRound(response);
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
    setIsSketcherOpen(true);
  }

  async function handleViewRoute(recommendation: NextRoundRecommendation) {
    setSelectedRoute(recommendation);
    const engine = String(recommendation.retrosynthesis_route.metadata?.engine ?? "");
    if (engine !== "fast_route_preview") {
      return;
    }
    setIsLoadingRoute(true);
    setError(null);
    try {
      const route = await fetchRetrosynthesisRoute({
        smiles: recommendation.smiles,
        sourceSmiles: recommendation.source_smiles,
        transformTitle: recommendation.transform_title,
        syntheticFeasibility: recommendation.synthetic_feasibility as unknown as Record<string, unknown>,
      });
      setSelectedRoute({ ...recommendation, retrosynthesis_route: route });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load the full synthesis route.");
    } finally {
      setIsLoadingRoute(false);
    }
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
    return <SynthesisRoutePage isLoadingRoute={isLoadingRoute} recommendation={selectedRoute} onBack={() => setSelectedRoute(null)} />;
  }

  const isEnumerateMode = mode === "enumerate";

  return (
    <section className="page-section design-space-page">
      <div className={isEnumerateMode ? "section-heading" : "section-heading with-actions"}>
        <div>
          <p className="eyebrow">{isEnumerateMode ? "Enumerate" : "Design"}</p>
          <h2>{isEnumerateMode ? "Reaction enumeration" : "MedChem idea design"}</h2>
        </div>
        {!isEnumerateMode && (
          <div className="design-space-controls">
            <label>
              Ideas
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
              Recommend ideas
            </button>
          </div>
        )}
      </div>

      {!uploadId && !projectId && <p className="status error">Upload CSV, SDF, or patent PDF compounds before {isEnumerateMode ? "enumerating." : "designing."}</p>}
      {error && <p className="status error">{error}</p>}

      {!isEnumerateMode && (
        <>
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

          <DesignAgentBrief
            admetColumns={admetColumns}
            commercialCatalogs={commercialCatalogs}
            designSpace={null}
            humanDesign={humanDesign}
            nextRound={nextRound}
            potencyColumn={potencyColumn}
            projectId={projectId}
            uploadId={uploadId}
          />

          <div className="design-tool-strip">
            <button className="secondary-button" onClick={() => setIsSketcherOpen(true)}>
              <Pencil size={16} />
              {humanDesign || sketchSmiles ? "Edit sketch" : "Open sketcher"}
            </button>
            {humanDesign ? (
              <span className="design-tool-status success">
                <CheckCircle2 size={15} />
                Human design saved
              </span>
            ) : sketchSmiles ? (
              <span className="design-tool-status">
                <Pencil size={15} />
                Sketch loaded
              </span>
            ) : null}
            <details className="advanced-tools-drawer">
              <summary>
                <ShoppingCart size={16} />
                REAL catalog
              </summary>
              <CommercialCatalogPanel
                catalogs={commercialCatalogs}
                isUploading={isUploadingCatalog}
                minSimilarity={minCommercialSimilarity}
                selectedCatalogId={selectedCatalogId}
                onCatalogChange={setSelectedCatalogId}
                onMinSimilarityChange={setMinCommercialSimilarity}
                onUpload={handleCommercialCatalogUpload}
              />
            </details>
          </div>

          {isSketcherOpen && (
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
              onClose={() => setIsSketcherOpen(false)}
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
          )}
          {nextRound ? (
            <NextRoundPanel
              design={nextRound}
              feedbackBySmiles={feedbackBySmiles}
              isSearchingCommercial={isSearchingCommercial}
              onFeedback={handleFeedback}
              onFindCommercial={handleFindCommercialAnalogs}
              onSketch={handleOpenSketcher}
              onViewRoute={handleViewRoute}
            />
          ) : (
            <NextRoundEmpty />
          )}
          {commercialSearchResult && <CommercialAnalogResults search={commercialSearchResult} />}
        </>
      )}

      {isEnumerateMode && (
        <>
          <EnumerateReactionPanel designSpace={designSpace} />

          <div className="section-heading with-actions design-space-heading">
            <div>
              <p className="eyebrow">Library</p>
              <h2>SyntheMol reaction space</h2>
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
                Force refresh
              </label>
              <button className="primary-button" disabled={!uploadId || isDesigning} onClick={handleDesignSpace}>
                {isDesigning ? <Loader2 className="spin" size={16} /> : <Sparkles size={16} />}
                {designSpace ? (forceDesignRefresh ? "Refresh enumeration" : "Reload library") : "Enumerate library"}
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
                      <strong>{designSpace.generated_count.toLocaleString()} enumerated compounds</strong>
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
              <strong>No enumerated library yet.</strong>
              <span>Run SyntheMol reactions to create clustered molecule choices.</span>
            </div>
          )}
        </>
      )}
    </section>
  );
}

function DesignAgentBrief({
  uploadId,
  projectId,
  designSpace,
  nextRound,
  humanDesign,
  commercialCatalogs,
  potencyColumn,
  admetColumns,
}: {
  uploadId?: string;
  projectId?: string;
  designSpace: DesignSpace | null;
  nextRound: NextRoundDesign | null;
  humanDesign: HumanDesign | null;
  commercialCatalogs: CommercialCatalog[];
  potencyColumn: string;
  admetColumns: string;
}) {
  const brief = buildDesignAgentBrief({
    uploadId,
    projectId,
    designSpace,
    nextRound,
    humanDesign,
    commercialCatalogs,
    potencyColumn,
    admetColumns,
  });

  return (
    <div className={`design-agent-brief ${brief.tone}`}>
      <div className="agent-brief-icon">{agentBriefIcon(brief.tone)}</div>
      <div className="agent-brief-copy">
        <span>{brief.label}</span>
        <strong>{brief.headline}</strong>
        <p>{brief.detail}</p>
      </div>
      <div className="agent-brief-chips">
        {brief.chips.map((chip) => (
          <span key={chip}>{chip}</span>
        ))}
      </div>
    </div>
  );
}

function buildDesignAgentBrief({
  uploadId,
  projectId,
  designSpace,
  nextRound,
  humanDesign,
  commercialCatalogs,
  potencyColumn,
  admetColumns,
}: {
  uploadId?: string;
  projectId?: string;
  designSpace: DesignSpace | null;
  nextRound: NextRoundDesign | null;
  humanDesign: HumanDesign | null;
  commercialCatalogs: CommercialCatalog[];
  potencyColumn: string;
  admetColumns: string;
}): { tone: AgentBriefTone; label: string; headline: string; detail: string; chips: string[] } {
  const hasScope = Boolean(uploadId || projectId);
  const admetCount = splitColumns(admetColumns).length;
  const endpoint = potencyColumn.trim() || nextRound?.potency_column || "potency endpoint";
  const catalogChip = `${commercialCatalogs.length} REAL catalog${commercialCatalogs.length === 1 ? "" : "s"}`;

  if (!hasScope) {
    return {
      tone: "blocked",
      label: "Agent readout",
      headline: "Upload SAR to start design reasoning",
      detail: "The agent needs project compounds before it can score analogs, train RF models, or rank make/test choices.",
      chips: ["No compounds", catalogChip, "Waiting for endpoint"],
    };
  }

  if (humanDesign) {
    return {
      tone: "learned",
      label: "Learning signal",
      headline: "Human preference captured",
      detail: `${humanDesign.transform_title || humanDesign.name} is now a positive chemist signal for future ranking.`,
      chips: [humanDesign.synthetic_feasibility.level, humanDesign.property_predictions.overall_level, compactGoal(humanDesign.property_goal)],
    };
  }

  if (!nextRound) {
    return {
      tone: "ready",
      label: "Next move",
      headline: "Rank the next make/test list",
      detail: `${endpoint} will anchor potency; ${admetCount ? `${admetCount} ADMET column${admetCount === 1 ? "" : "s"}` : "descriptor guardrails"} will shape MPO.`,
      chips: [projectId ? "Project feedback on" : "Upload scope", endpoint, catalogChip],
    };
  }

  const counts = recommendationCounts(nextRound.recommendations);
  const makeNowCount = nextRound.recommendations.filter((recommendation) => makeDecisionLabel(recommendation) === "Make now").length;
  const actionableCount = makeNowCount || counts.easy;
  const pick = selectAgentPick(nextRound.recommendations);

  if (designSpace) {
    const modelSummary = modelConfidenceSummary(designSpace.metadata);
    return {
      tone: "library",
      label: "Decision state",
      headline: "Shortlist and design library are ready",
      detail: pick
        ? `Agent pick: ${pick.transform_title ?? pick.name}; ${designSpace.cluster_count} clusters keep broader chemistry choices available.`
        : `${designSpace.cluster_count} clusters keep broader chemistry choices available.`,
      chips: [`${nextRound.recommendations.length} ranked`, `${designSpace.generated_count.toLocaleString()} saved`, modelSummary.label],
    };
  }

  return {
    tone: "review",
    label: "Agent pick",
    headline: pick ? `${pick.transform_title ?? pick.name}` : "Review the ranked shortlist",
    detail: pick
      ? `${makeDecisionLabel(pick)} · ${actionableCount} actionable candidate${actionableCount === 1 ? "" : "s"} · ${counts.lowRisk} low-risk.`
      : `${counts.easy} easy-make candidates and ${counts.lowRisk} low-risk candidates are ready for review.`,
    chips: [`${nextRound.recommendations.length} ranked`, `${counts.easy} easy make`, `${counts.lowRisk} low risk`],
  };
}

function agentBriefIcon(tone: AgentBriefTone) {
  if (tone === "blocked") return <AlertTriangle size={20} />;
  if (tone === "learned") return <CheckCircle2 size={20} />;
  if (tone === "library") return <Network size={20} />;
  return <Sparkles size={20} />;
}

function NextRoundEmpty() {
  return (
    <div className="next-round-empty">
      <Sparkles size={24} />
      <strong>No next-round list yet.</strong>
      <span>Choose endpoints, then recommend.</span>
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

function EnumerateReactionPanel({ designSpace }: { designSpace: DesignSpace | null }) {
  return (
    <div className="enumerate-reaction-panel">
      <div className="enumerate-reaction-header">
        <div>
          <p className="eyebrow">Reaction menu</p>
          <h3>Enumeration chemistry</h3>
        </div>
        <span>{designSpace ? `${designSpace.generated_count.toLocaleString()} molecules` : "Ready to enumerate"}</span>
      </div>
      <div className="enumerate-reaction-grid">
        {ENUMERATION_REACTIONS.map((reaction) => {
          const count = reactionDesignCount(designSpace, reaction.matchers);
          return (
            <div className="enumerate-reaction-card" key={reaction.id}>
              <div>
                <FlaskConical size={18} />
                <strong>{reaction.label}</strong>
              </div>
              <span>{reaction.reaction}</span>
              <small>{count === null ? "available" : `${count.toLocaleString()} molecules`}</small>
            </div>
          );
        })}
      </div>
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
  onClose,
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
  onClose: () => void;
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
          <h3>Molecule sketcher</h3>
          <span>{sourceLabel ? `Editing ${sourceLabel}` : "Chemist-authored structure"}</span>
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
          <button className="icon-button" onClick={onClose} title="Hide sketcher">
            <X size={16} />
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
                <span>Evaluate to preview properties.</span>
              </div>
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
  const agentPick = useMemo(() => selectAgentPick(design.recommendations), [design.recommendations]);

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
      <div className="recommendation-grid">
        {visibleRecommendations.map((recommendation) => (
          <RecommendationCard
            feedback={feedbackBySmiles[recommendation.smiles]?.feedback}
            isSearchingCommercial={isSearchingCommercial}
            isAgentPick={recommendation.smiles === agentPick?.smiles}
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
  isAgentPick,
  onFeedback,
  onFindCommercial,
  onSketch,
  onViewRoute,
}: {
  recommendation: NextRoundRecommendation;
  feedback?: string;
  isSearchingCommercial: boolean;
  isAgentPick: boolean;
  onFeedback: (recommendation: NextRoundRecommendation, feedback: DesignFeedbackValue, reason?: string) => void;
  onFindCommercial: (recommendation: NextRoundRecommendation) => void;
  onSketch: (recommendation: NextRoundRecommendation) => void;
  onViewRoute: (recommendation: NextRoundRecommendation) => void;
}) {
  const alert = recommendation.alerts[0];
  const feasibility = recommendation.synthetic_feasibility;
  const [feedbackReason, setFeedbackReason] = useState(defaultFeedbackReason(recommendation));
  return (
    <article className={`recommendation-card priority-${recommendation.priority}${isAgentPick ? " agent-pick" : ""}`}>
      <div className="recommendation-topline">
        <div className="recommendation-priority-row">
          <span>{recommendation.priority}</span>
          {isAgentPick && (
            <b className="agent-pick-badge">
              <Sparkles size={12} />
              Agent pick
            </b>
          )}
        </div>
        <strong>{(recommendation.quality_score ?? recommendation.score).toFixed(1)}</strong>
      </div>
      <div className="quality-line">
        <span>{bucketLabel(recommendation.selection_bucket)}</span>
        <small>rank {recommendation.score.toFixed(1)}</small>
        {recommendation.novelty_score !== null && recommendation.novelty_score !== undefined && (
          <small>novelty {Math.round(recommendation.novelty_score * 100)}%</small>
        )}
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
      <div className="recommendation-hypothesis">
        <Sparkles size={14} />
        <span>{recommendation.design_hypothesis ?? "Focused SAR hypothesis with route and property checks."}</span>
      </div>
      <div className="recommendation-signal-row">
        <div className="feasibility-line">
          {feasibility.level === "easy" ? <CheckCircle2 size={15} /> : <AlertTriangle size={15} />}
          <span>
            {feasibility.level} synthesis · {Math.round(feasibility.score * 100)}%
          </span>
        </div>
        {recommendation.property_predictions && <PropertyPredictionChips predictionBundle={recommendation.property_predictions} />}
      </div>
      <div className="recommendation-card-actions">
        <button className="route-link-button" onClick={() => onViewRoute(recommendation)} title="Open full synthesis route">
          <FlaskConical size={15} />
          Route
        </button>
        <button className="route-link-button sketch-variant-button" onClick={() => onSketch(recommendation)} title="Load this molecule in the human sketcher">
          <Pencil size={15} />
          Sketch
        </button>
        <button className="route-link-button commercial-search-button" disabled={isSearchingCommercial} onClick={() => onFindCommercial(recommendation)} title="Find high-similarity Enamine REAL analogs">
          {isSearchingCommercial ? <Loader2 className="spin" size={15} /> : <ShoppingCart size={15} />}
          REAL
        </button>
      </div>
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
        <summary>Details</summary>
        <LabMeetingBrief recommendation={recommendation} />
        {recommendation.selection_reasons.length > 0 && (
          <div className="selection-reason-row">
            {recommendation.selection_reasons.slice(0, 3).map((reason) => (
              <span key={reason}>{reason}</span>
            ))}
          </div>
        )}
        <small>{alert ? alert.message : recommendation.main_risk}</small>
        <label className="feedback-reason-select">
          Feedback reason
          <select value={feedbackReason} onChange={(event) => setFeedbackReason(event.target.value)}>
            {[...FEEDBACK_REASONS.like, ...FEEDBACK_REASONS.dislike].map((reason) => (
              <option key={reason} value={reason}>{reason}</option>
            ))}
          </select>
        </label>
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

function selectAgentPick(recommendations: NextRoundRecommendation[]) {
  return recommendations.reduce<NextRoundRecommendation | null>((best, recommendation) => {
    if (!best) return recommendation;
    return agentPickScore(recommendation) > agentPickScore(best) ? recommendation : best;
  }, null);
}

function agentPickScore(recommendation: NextRoundRecommendation) {
  let score = recommendation.quality_score ?? recommendation.score;
  if (recommendation.priority === "high") score += 2;
  if (recommendation.synthetic_feasibility.level === "easy") score += 8;
  if (recommendation.synthetic_feasibility.level === "moderate") score += 3;
  if (recommendation.synthetic_feasibility.level === "hard") score -= 8;
  if (recommendation.retrosynthesis_route.confidence === "high") score += 3;
  if (recommendation.retrosynthesis_route.confidence === "low") score -= 5;
  if (recommendation.property_predictions.overall_level === "favorable") score += 5;
  if (recommendation.property_predictions.overall_level === "caution") score -= 2;
  if (recommendation.property_predictions.overall_level === "risk") score -= 7;
  if (hasMajorAlert(recommendation)) score -= 7;
  return score + Math.max(-6, Math.min(6, recommendation.preference_adjustment || 0));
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
  if (bucket === "novel_vector") return "Novel vector";
  if (bucket === "feedback_match") return "Feedback match";
  if (bucket === "exploratory") return "Exploratory";
  return "Balanced";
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
        <strong>REAL catalog</strong>
        <span>{catalogs.length ? `${catalogs.length} catalog${catalogs.length === 1 ? "" : "s"} available` : "Upload or use the default catalog"}</span>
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

function SynthesisRoutePage({
  recommendation,
  isLoadingRoute,
  onBack,
}: {
  recommendation: NextRoundRecommendation;
  isLoadingRoute: boolean;
  onBack: () => void;
}) {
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
          {isLoadingRoute && (
            <span className="route-loading-line">
              <Loader2 className="spin" size={14} />
              Loading full route analysis
            </span>
          )}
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

function compactGoal(value: string) {
  const cleaned = value.trim();
  if (!cleaned) return "chemist goal";
  return cleaned.length > 28 ? `${cleaned.slice(0, 25)}...` : cleaned;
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
  const engine = String(metadata.generation_engine ?? "");
  if (engine === "synthemol-cli") return "SyntheMol library";
  if (engine === "synthemol-style-fallback") return "SyntheMol-style library";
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
    { id: "scaffold-hop", label: "Heteroaryl hops", summary: "ring and electronics swaps" },
    { id: "sp3", label: "sp3 escape", summary: "shape and exit-vector diversity" },
    { id: "bioisostere", label: "Bioisostere vectors", summary: "amide, acid, sulfonyl replacements" },
    { id: "solubility", label: "Solubility rescue", summary: "polar caps and basic tails" },
    { id: "double", label: "Double-vector SAR", summary: "two-site exploration probes" },
    { id: "diverse", label: "Diverse choices", summary: "large exploratory reservoirs" },
  ].map((lane) => ({ ...lane, clusterIds: [] as number[], compoundCount: 0 }));

  clusters.forEach((cluster) => {
    const point = cluster.representative;
    const props = point.properties ?? {};
    const logp = Number(props.logp);
    const tpsa = Number(props.tpsa);
    const strategy = String(props.design_strategy ?? "");
    const mode = String(props.substitution_mode ?? "");
    const laneId =
      mode === "double-vector"
        ? "double"
        : strategy.includes("aryl_heteroaryl")
          ? "scaffold-hop"
          : strategy.includes("sp3")
            ? "sp3"
            : strategy.includes("amide") || strategy.includes("sulfonyl")
              ? "bioisostere"
              : strategy.includes("basic") || strategy.includes("polar") || Number.isFinite(logp) && logp <= 2.6 && Number.isFinite(tpsa) && tpsa >= 75
                ? "solubility"
                : point.score >= 72 && Object.keys(point.model_predictions ?? {}).length > 0
        ? "potency"
        : "diverse";
    const lane = laneSeeds.find((item) => item.id === laneId) ?? laneSeeds[laneSeeds.length - 1];
    lane.clusterIds.push(cluster.cluster_id);
    lane.compoundCount += cluster.size;
  });

  return laneSeeds.filter((lane) => lane.clusterIds.length > 0);
}

function reactionDesignCount(designSpace: DesignSpace | null, matchers: string[]) {
  if (!designSpace) return null;
  return designSpace.points.filter((point) => {
    const props = point.properties ?? {};
    const haystack = `${props.design_strategy ?? ""} ${props.synthemol_reaction ?? ""} ${props.substitution_mode ?? ""}`.toLowerCase();
    return matchers.some((matcher) => haystack.includes(matcher.toLowerCase()));
  }).length;
}

function clusterStrategy(cluster: DesignSpaceCluster) {
  const point = cluster.representative;
  const props = point.properties ?? {};
  const logp = Number(props.logp);
  const tpsa = Number(props.tpsa);
  const mw = Number(props.mol_weight);
  const strategy = String(props.design_strategy ?? "");
  const mode = String(props.substitution_mode ?? "");
  const hasPredictions = Object.keys(point.model_predictions ?? {}).length > 0;

  if (mode === "double-vector") {
    return {
      label: "Double-vector SAR probe",
      rationale: "Two-site substitutions create larger SAR jumps and help escape local analog neighborhoods.",
    };
  }
  if (strategy.includes("aryl_heteroaryl")) {
    return {
      label: "Heteroaryl scaffold-hop",
      rationale: "Ring swaps and heteroatom placement test electronics, polarity, and IP space beyond simple substituent scans.",
    };
  }
  if (strategy.includes("sp3")) {
    return {
      label: "sp3 escape lane",
      rationale: "Saturated rings and shape changes add three-dimensionality instead of another flat aryl analog.",
    };
  }
  if (strategy.includes("amide") || strategy.includes("sulfonyl")) {
    return {
      label: "Bioisostere vector",
      rationale: "Amide, acid, and sulfonyl replacements probe polarity and H-bonding while keeping a synthetically readable vector.",
    };
  }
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
