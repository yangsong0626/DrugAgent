from __future__ import annotations

import csv
import math
import shutil
import subprocess
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont
from rdkit import Chem
from rdkit.Chem import Draw

from app.chem.descriptors import calculate_descriptors
from app.services.design_preferences import build_preference_profile
from app.services.design_proposal_report import build_design_proposal_report
from app.services.next_round_design import generate_next_round_designs
from app.services.sar_workbench import build_sar_workbench


ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "artifacts"
FRAME_DIR = Path("/private/tmp/drugagent_demo_frames")
VIDEO_PATH = OUT_DIR / "drugagent_medchem_demo.mp4"
FPS = 24
WIDTH = 1280
HEIGHT = 720

COLORS = {
    "bg": (246, 248, 251),
    "navy": (16, 35, 49),
    "ink": (20, 35, 45),
    "muted": (80, 98, 112),
    "line": (216, 226, 234),
    "white": (255, 255, 255),
    "green": (35, 103, 94),
    "mint": (234, 248, 240),
    "red": (184, 50, 69),
    "rose": (255, 241, 242),
    "gold": (199, 131, 31),
    "blue": (47, 111, 173),
}


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    if FRAME_DIR.exists():
        shutil.rmtree(FRAME_DIR)
    FRAME_DIR.mkdir(parents=True, exist_ok=True)

    molecules = load_molecules()
    sar = build_sar_workbench(
        molecules,
        potency_column="ic50_nm",
        admet_columns=["clint_ul_min_mg"],
        min_fold_change=1.5,
    )
    first_design = generate_next_round_designs(
        molecules,
        potency_column="ic50_nm",
        admet_columns=["clint_ul_min_mg"],
        count=12,
        constraints={"max_mw": 560, "max_logp": 5.5, "max_tpsa": 150, "prefer_one_step_from_existing": True},
    )
    liked = first_design["recommendations"][0]
    profile = build_preference_profile([{"smiles": liked["smiles"], "feedback": "like", "design": liked}])
    learned_design = generate_next_round_designs(
        molecules,
        potency_column="ic50_nm",
        admet_columns=["clint_ul_min_mg"],
        count=12,
        constraints={"max_mw": 560, "max_logp": 5.5, "max_tpsa": 150, "prefer_one_step_from_existing": True},
        preference_profile=profile,
    )
    proposal = build_design_proposal_report(
        molecules,
        project_name="MC4R Lead Optimization Demo",
        potency_column="ic50_nm",
        admet_columns=["clint_ul_min_mg"],
        count=8,
        min_fold_change=1.5,
        preference_profile=profile,
    )

    context = {
        "molecules": molecules,
        "sar": sar,
        "first_design": first_design,
        "liked": liked,
        "learned_design": learned_design,
        "proposal": proposal,
    }

    scenes = [
        (scene_title, 3.2),
        (scene_intake, 4.0),
        (scene_sar, 4.8),
        (scene_design, 5.0),
        (scene_feedback, 4.4),
        (scene_report, 4.6),
    ]

    frame_index = 0
    for renderer, seconds in scenes:
        total = int(seconds * FPS)
        for i in range(total):
            progress = i / max(total - 1, 1)
            image = renderer(context, progress)
            image.save(FRAME_DIR / f"frame_{frame_index:04d}.png")
            frame_index += 1

    encode_video()
    print(VIDEO_PATH)


def encode_video() -> None:
    common = [
        "ffmpeg",
        "-y",
        "-framerate",
        str(FPS),
        "-i",
        str(FRAME_DIR / "frame_%04d.png"),
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
    ]
    h264 = [*common, "-c:v", "libx264", str(VIDEO_PATH)]
    fallback = [*common, "-c:v", "mpeg4", "-q:v", "3", str(VIDEO_PATH)]
    try:
        subprocess.run(h264, check=True)
    except subprocess.CalledProcessError:
        subprocess.run(fallback, check=True)


def load_molecules() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with (ROOT / "sample_data" / "sar_example_compounds.csv").open() as handle:
        for idx, row in enumerate(csv.DictReader(handle), start=1):
            mol = Chem.MolFromSmiles(row["smiles"])
            if mol is None:
                continue
            descriptors = calculate_descriptors(mol)
            rows.append(
                {
                    "id": idx,
                    "upload_id": "demo",
                    "name": row["compound_id"],
                    "smiles": Chem.MolToSmiles(mol, canonical=True),
                    "source_filename": "sar_example_compounds.csv",
                    "properties": {
                        "compound_id": row["compound_id"],
                        "ic50_nm": float(row["ic50_nm"]),
                        "clint_ul_min_mg": float(row["clint_ul_min_mg"]),
                    },
                    **descriptors,
                }
            )
    return rows


def base_canvas() -> tuple[Image.Image, ImageDraw.ImageDraw]:
    image = Image.new("RGB", (WIDTH, HEIGHT), COLORS["bg"])
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 245, HEIGHT), fill=COLORS["navy"])
    draw.rounded_rectangle((28, 28, 76, 76), radius=8, outline=(158, 230, 193), fill=(21, 52, 71), width=1)
    draw.text((42, 43), "SAR", fill=(158, 230, 193), font=font(15, bold=True))
    draw.text((92, 31), "DrugAgent", fill=(248, 250, 252), font=font(22, bold=True))
    draw.text((92, 58), "MedChem Copilot", fill=(182, 199, 212), font=font(12))
    for y, label in [(132, "Upload"), (182, "Molecules"), (232, "SAR"), (282, "Design"), (332, "Report")]:
        active = label in {"SAR", "Design", "Report"}
        fill = (29, 58, 76) if active else COLORS["navy"]
        draw.rounded_rectangle((22, y, 220, y + 38), radius=8, fill=fill)
        draw.text((54, y + 9), label, fill=(255, 255, 255) if active else (217, 231, 239), font=font(14, bold=True))
    return image, draw


def scene_title(ctx: dict[str, Any], p: float) -> Image.Image:
    image, draw = base_canvas()
    x = 310
    draw.text((x, 86), "Demo: 药物化学项目副驾驶", fill=COLORS["ink"], font=font(44, bold=True))
    draw.text((x, 145), "从项目数据到 SAR、下一轮设计、偏好学习和 proposal report", fill=COLORS["muted"], font=font(24))
    steps = ["上传项目数据", "自动识别 assay", "SAR Workbench", "推荐下一轮 design", "喜欢/不喜欢反馈", "生成报告和 timeline"]
    for i, step in enumerate(steps):
        tx = x + (i % 3) * 292
        ty = 250 + (i // 3) * 155
        card(draw, tx, ty, 250, 108, step, str(i + 1), COLORS["green"] if i <= int(p * 6) else COLORS["blue"])
    mol_image = molecule_image(ctx["molecules"][2]["smiles"], (290, 220))
    image.paste(mol_image, (805, 448), mol_image if mol_image.mode == "RGBA" else None)
    draw.text((315, 620), "真实样例: 5 个 SAR compounds, IC50 + Clint 数据", fill=COLORS["muted"], font=font(20, bold=True))
    return image


def scene_intake(ctx: dict[str, Any], p: float) -> Image.Image:
    image, draw = base_canvas()
    header(draw, "1. 项目化数据导入", "CSV / SDF / patent PDF 进入同一个 MedChem Project")
    panel(draw, 300, 165, 880, 420)
    draw.text((335, 196), "Lead Optimization Project", fill=COLORS["ink"], font=font(28, bold=True))
    draw.text((335, 236), "sar_example_compounds.csv", fill=COLORS["muted"], font=font(18))
    draw.rounded_rectangle((335, 286, 1130, 520), radius=8, outline=COLORS["line"], fill=(251, 252, 253))
    columns = ["compound_id", "SMILES", "ic50_nm", "clint_ul_min_mg"]
    xs = [360, 555, 835, 960]
    for x, col in zip(xs, columns):
        draw.text((x, 310), col, fill=COLORS["ink"], font=font(16, bold=True))
    for r, mol in enumerate(ctx["molecules"][:5]):
        y = 350 + r * 32
        draw.text((360, y), mol["name"], fill=COLORS["muted"], font=font(15))
        draw.text((555, y), shorten(mol["smiles"], 30), fill=COLORS["muted"], font=font(15))
        draw.text((845, y), str(int(mol["properties"]["ic50_nm"])), fill=COLORS["green"], font=font(15, bold=True))
        draw.text((985, y), str(int(mol["properties"]["clint_ul_min_mg"])), fill=COLORS["gold"], font=font(15, bold=True))
    draw.text((335, 552), "自动识别: potency = ic50_nm, ADMET = clint_ul_min_mg", fill=COLORS["green"], font=font(21, bold=True))
    return image


def scene_sar(ctx: dict[str, Any], p: float) -> Image.Image:
    image, draw = base_canvas()
    sar = ctx["sar"]["summary"]
    header(draw, "2. SAR Workbench", "自动生成 matched-pair evidence、R-group table 和 SAR hypotheses")
    metrics = [
        (f"{sar['analyzable_compound_count']}", "analyzable compounds"),
        (f"{sar['scaffold_count']}", "scaffolds"),
        (f"{sar['matched_pair_count']}", "matched pairs"),
    ]
    for i, (value, label) in enumerate(metrics):
        metric(draw, 300 + i * 285, 145, value, label)
    evidence = sar["evidence_table"][:2]
    for i, row in enumerate(evidence):
        y = 300 + i * 165
        panel(draw, 300, y, 870, 130)
        draw.text((325, y + 20), f"{row['fold_change']:.1f}x potency improvement", fill=COLORS["green"], font=font(22, bold=True))
        draw.text((325, y + 54), f"{row['weaker_substitution']}  →  {row['stronger_substitution']}", fill=COLORS["ink"], font=font(18))
        draw.text((325, y + 87), row["note"], fill=COLORS["muted"], font=font(15))
        left = molecule_image(ctx["molecules"][row["weaker_compound_id"] - 1]["smiles"], (180, 120))
        right = molecule_image(ctx["molecules"][row["stronger_compound_id"] - 1]["smiles"], (180, 120))
        image.paste(left, (790, y + 8), left if left.mode == "RGBA" else None)
        image.paste(right, (980, y + 8), right if right.mode == "RGBA" else None)
    draw.text((300, 620), shorten(sar["key_sar_trends"][0], 100), fill=COLORS["ink"], font=font(20, bold=True))
    return image


def scene_design(ctx: dict[str, Any], p: float) -> Image.Image:
    image, draw = base_canvas()
    header(draw, "3. 下一轮 Design 推荐", "每个候选都有 score、benefit、risk 和 synthetic feasibility")
    recommendations = ctx["first_design"]["recommendations"][:3]
    for i, rec in enumerate(recommendations):
        x = 300 + i * 300
        recommendation_card(draw, image, x, 170, rec)
    draw.text((300, 615), "候选由保守 RDKit transforms 生成，并按目标函数、alerts、合成可行性排序", fill=COLORS["muted"], font=font(20))
    return image


def scene_feedback(ctx: dict[str, Any], p: float) -> Image.Image:
    image, draw = base_canvas()
    before = ctx["liked"]
    after = next(item for item in ctx["learned_design"]["recommendations"] if item["smiles"] == before["smiles"])
    header(draw, "4. 用户反馈让推荐变聪明", "药化学家喜欢/不喜欢 design 后，系统学习 transform 和属性偏好")
    recommendation_card(draw, image, 320, 190, before, title="Before feedback")
    draw.rounded_rectangle((625, 318, 760, 370), radius=8, fill=COLORS["mint"], outline=(139, 211, 174))
    draw.text((650, 333), "Like 👍", fill=COLORS["green"], font=font(20, bold=True))
    recommendation_card(draw, image, 820, 190, after, title="After reranking")
    draw.text((320, 575), f"Preference adjustment: +{after['preference_adjustment']:.1f}", fill=COLORS["green"], font=font(24, bold=True))
    draw.text((320, 612), after["preference_reasons"][0] if after["preference_reasons"] else "Similar designs are boosted in the next round.", fill=COLORS["muted"], font=font(18))
    return image


def scene_report(ctx: dict[str, Any], p: float) -> Image.Image:
    image, draw = base_canvas()
    proposal = ctx["proposal"]
    header(draw, "5. Proposal Report + Project Memory", "一键生成 Markdown/DOCX，并把决策写入 project timeline")
    panel(draw, 300, 150, 500, 450)
    draw.text((330, 178), "MedChem Design Proposal", fill=COLORS["ink"], font=font(26, bold=True))
    bullets = [
        f"{proposal['compound_count']} uploaded compounds analyzed",
        f"{len(proposal['design']['recommendations'])} ranked next-round analogs",
        "SAR basis + synthesis feasibility",
        "Top recommendation detail",
        "Decision record saved",
    ]
    for i, bullet in enumerate(bullets):
        y = 240 + i * 55
        draw.ellipse((330, y + 5, 344, y + 19), fill=COLORS["green"])
        draw.text((360, y), bullet, fill=COLORS["muted"], font=font(20))
    panel(draw, 850, 150, 330, 450)
    draw.text((880, 178), "Decision timeline", fill=COLORS["ink"], font=font(25, bold=True))
    timeline = [
        ("design_proposal", "Prioritize top analogs"),
        ("design_feedback", "Liked hydroxyethoxy scan"),
        ("checkpoint", "Track Clint trade-off"),
    ]
    for i, (kind, text) in enumerate(timeline):
        y = 245 + i * 95
        draw.rounded_rectangle((880, y, 1145, y + 62), radius=8, fill=(251, 252, 253), outline=COLORS["line"])
        draw.text((898, y + 10), kind, fill=COLORS["green"], font=font(13, bold=True))
        draw.text((898, y + 32), text, fill=COLORS["ink"], font=font(16, bold=True))
    draw.text((300, 635), "输出文件: medchem_design_proposal.md / .docx", fill=COLORS["green"], font=font(22, bold=True))
    return image


def header(draw: ImageDraw.ImageDraw, title: str, subtitle: str) -> None:
    draw.text((300, 70), title, fill=COLORS["ink"], font=font(38, bold=True))
    draw.text((300, 122), subtitle, fill=COLORS["muted"], font=font(20))


def panel(draw: ImageDraw.ImageDraw, x: int, y: int, w: int, h: int) -> None:
    draw.rounded_rectangle((x, y, x + w, y + h), radius=8, fill=COLORS["white"], outline=COLORS["line"])


def metric(draw: ImageDraw.ImageDraw, x: int, y: int, value: str, label: str) -> None:
    panel(draw, x, y, 240, 105)
    draw.text((x + 24, y + 18), value, fill=COLORS["green"], font=font(36, bold=True))
    draw.text((x + 24, y + 66), label, fill=COLORS["muted"], font=font(15, bold=True))


def card(draw: ImageDraw.ImageDraw, x: int, y: int, w: int, h: int, title: str, badge: str, color: tuple[int, int, int]) -> None:
    panel(draw, x, y, w, h)
    draw.rounded_rectangle((x + 18, y + 18, x + 56, y + 56), radius=8, fill=color)
    draw.text((x + 31, y + 27), badge, fill=COLORS["white"], font=font(18, bold=True))
    draw.text((x + 74, y + 25), title, fill=COLORS["ink"], font=font(20, bold=True))


def recommendation_card(draw: ImageDraw.ImageDraw, image: Image.Image, x: int, y: int, rec: dict[str, Any], title: str | None = None) -> None:
    panel(draw, x, y, 265, 360)
    if title:
        draw.text((x, y - 36), title, fill=COLORS["muted"], font=font(18, bold=True))
    draw.rounded_rectangle((x + 18, y + 18, x + 78, y + 44), radius=13, fill=COLORS["mint"])
    draw.text((x + 29, y + 23), rec["priority"], fill=COLORS["green"], font=font(12, bold=True))
    draw.text((x + 200, y + 18), f"{rec['score']:.1f}", fill=COLORS["ink"], font=font(22, bold=True))
    mol = molecule_image(rec["smiles"], (215, 135))
    image.paste(mol, (x + 25, y + 58), mol if mol.mode == "RGBA" else None)
    draw.text((x + 20, y + 210), shorten(rec.get("transform_title") or rec["name"], 27), fill=COLORS["ink"], font=font(17, bold=True))
    draw.text((x + 20, y + 240), shorten(rec["expected_benefit"], 35), fill=COLORS["green"], font=font(14, bold=True))
    draw.text((x + 20, y + 273), f"{rec['synthetic_feasibility']['level']} synthesis", fill=COLORS["muted"], font=font(15, bold=True))
    draw.text((x + 20, y + 304), shorten(rec["main_risk"], 42), fill=COLORS["red"], font=font(12))


def molecule_image(smiles: str, size: tuple[int, int]) -> Image.Image:
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        return Image.new("RGBA", size, (255, 255, 255, 0))
    img = Draw.MolToImage(mol, size=size).convert("RGBA")
    return img


def font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    candidates = [
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf" if bold else "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
    ]
    for path in candidates:
        try:
            return ImageFont.truetype(path, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def shorten(text: Any, max_len: int) -> str:
    text = str(text)
    return text if len(text) <= max_len else text[: max_len - 3].rstrip() + "..."


if __name__ == "__main__":
    main()
