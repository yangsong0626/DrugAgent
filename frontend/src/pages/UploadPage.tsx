import { FileUp, FlaskConical, Loader2, Sparkles } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { createProject, fetchDemoDatasets, loadDemoDataset, uploadProjectCompoundFile } from "../api/client";
import type { DemoDatasetRecord, MoleculeRecord } from "../types/molecule";

interface UploadPageProps {
  onUploadComplete: (uploadId: string, molecules: MoleculeRecord[], projectId?: string, projectName?: string) => void;
}

const FALLBACK_DEMOS: DemoDatasetRecord[] = [
  {
    id: "chembl_mc4r",
    filename: "chembl_mc4r_cyp3a4_sar_admet.csv",
    title: "ChEMBL MC4R / CYP3A4 SAR & ADMET",
    project_name: "MC4R Lead Optimization (ChEMBL Demo)",
    description: "Real ChEMBL MC4R potency & CYP3A4 liability series for SAR lanes, MMP trends, and analog design.",
    badge: "Real ChEMBL",
    compound_count: 55,
  },
  {
    id: "decoy_300",
    filename: "decoy_sar_admet_300.csv",
    title: "300-Compound SAR + Full ADMET Benchmark",
    project_name: "300-Compound SAR/ADMET Cockpit Demo",
    description: "Simulated 300-compound series with IC50, CLint, solubility, Caco-2, hERG, CYP3A4, and Ames fields.",
    badge: "300 cmpds",
    compound_count: 300,
  },
  {
    id: "sar_quick",
    filename: "sar_example_compounds.csv",
    title: "Quick SAR Matched-Pair Mini-Set",
    project_name: "Quick SAR Mini-Set",
    description: "Compact matched-pair compound set for instant SAR summary and analog testing.",
    badge: "Fast",
    compound_count: 6,
  },
];

export function UploadPage({ onUploadComplete }: UploadPageProps) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [isUploading, setIsUploading] = useState(false);
  const [loadingDemoId, setLoadingDemoId] = useState<string | null>(null);
  const [demos, setDemos] = useState<DemoDatasetRecord[]>(FALLBACK_DEMOS);
  const [error, setError] = useState<string | null>(null);
  const [summary, setSummary] = useState<string | null>(null);
  const [projectName, setProjectName] = useState("Lead Optimization Project");

  useEffect(() => {
    fetchDemoDatasets()
      .then((items) => {
        if (items.length) setDemos(items);
      })
      .catch(() => undefined);
  }, []);

  async function handleUpload() {
    if (!file) return;
    setError(null);
    setSummary(null);
    setIsUploading(true);
    try {
      const project = await createProject({ name: projectName.trim() || "Lead Optimization Project" });
      const response = await uploadProjectCompoundFile(project.id, file);
      setSummary(`${response.imported_count} compounds imported, ${response.skipped_count} skipped`);
      onUploadComplete(response.upload_id, response.molecules, project.id, project.name);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setIsUploading(false);
    }
  }

  async function handleLoadDemo(demo: DemoDatasetRecord) {
    setError(null);
    setSummary(null);
    setLoadingDemoId(demo.id);
    try {
      const response = await loadDemoDataset(demo.id, demo.project_name);
      setSummary(`Loaded ${response.imported_count} demo compounds from ${demo.filename}`);
      onUploadComplete(response.upload_id, response.molecules, response.project_id ?? undefined, demo.project_name);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load demo dataset");
    } finally {
      setLoadingDemoId(null);
    }
  }

  return (
    <section className="page-section">
      <div className="section-heading">
        <p className="eyebrow">Compound intake</p>
        <h2>Upload compound data</h2>
      </div>

      <div className="demo-section">
        <div className="demo-section-header">
          <Sparkles size={16} />
          <strong>One-click demo projects</strong>
          <span>Try DrugAgent immediately with bundled SAR/ADMET datasets</span>
        </div>
        <div className="demo-grid">
          {demos.map((demo) => (
            <button
              key={demo.id}
              type="button"
              className="demo-card"
              disabled={isUploading || loadingDemoId !== null}
              onClick={() => handleLoadDemo(demo)}
            >
              <div className="demo-card-top">
                <span className="demo-badge">{demo.badge}</span>
                <span className="demo-count">{demo.compound_count} compounds</span>
              </div>
              <strong>{demo.title}</strong>
              <p>{demo.description}</p>
              <span className="demo-cta">
                {loadingDemoId === demo.id ? (
                  <>
                    <Loader2 className="spin" size={14} /> Loading project...
                  </>
                ) : (
                  <>
                    <FlaskConical size={14} /> Load demo
                  </>
                )}
              </span>
            </button>
          ))}
        </div>
      </div>

      <div className="project-intake-row">
        <label>
          Project name
          <input value={projectName} onChange={(event) => setProjectName(event.target.value)} />
        </label>
      </div>

      <div
        className="upload-zone"
        onClick={() => inputRef.current?.click()}
        onDragOver={(event) => event.preventDefault()}
        onDrop={(event) => {
          event.preventDefault();
          setFile(event.dataTransfer.files?.[0] ?? null);
        }}
      >
        <FileUp size={36} />
        <div>
          <strong>{file ? file.name : "Drop a CSV, SDF, or patent PDF file"}</strong>
          <span>PDF extraction imports text-encoded SMILES, resolves IUPAC names via PubChem, or runs OCR fallback.</span>
        </div>
        <input
          ref={inputRef}
          type="file"
          accept=".csv,.sdf,.pdf,application/pdf"
          onChange={(event) => setFile(event.target.files?.[0] ?? null)}
          hidden
        />
      </div>

      <div className="actions-row">
        <button className="primary-button" disabled={!file || isUploading || loadingDemoId !== null} onClick={handleUpload}>
          {isUploading ? <Loader2 className="spin" size={18} /> : <FileUp size={18} />}
          Import compounds
        </button>
      </div>

      {error && <p className="status error">{error}</p>}
      {summary && <p className="status success">{summary}</p>}
    </section>
  );
}
