# DrugAgent

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![CI](https://github.com/yangsong0626/DrugAgent/actions/workflows/ci.yml/badge.svg)](https://github.com/yangsong0626/DrugAgent/actions/workflows/ci.yml)
[![Python 3.8+](https://img.shields.io/badge/Python-3.8%2B-3776AB.svg)](backend/requirements.txt)
[![RDKit](https://img.shields.io/badge/RDKit-2D%20Cheminformatics-0F766E.svg)](backend/requirements.txt)

[English](README.md) | 中文文档

DrugAgent 是一个本地运行的药物化学设计工作台，用于将化合物 CSV、SDF 数据或专利 PDF 转化为构效关系（SAR）分析、类似物设计方案与项目汇报文档。

![DrugAgent 仪表盘（ChEMBL MC4R 示例项目）](docs/screenshots/dashboard.png)

## 核心功能

DrugAgent 由 FastAPI + RDKit 后端与 React + Ketcher 前端组成。

- **多格式化合物导入**：支持 CSV、SDF 与专利 PDF。PDF 解析优先提取可选文本中的 SMILES，若仅有 IUPAC 名称则通过 PubChem PUG-REST 转换为 SMILES，扫描版 PDF 自动回退至 Tesseract OCR。
- **描述符计算与骨架聚类**：导入后自动计算 RDKit 理化性质（`MW`、`LogP`、`HBD`、`HBA`、`TPSA`、`RotB`）并按 Morgan 指纹相似度聚类。
- **SAR 端点识别与匹配分子对分析**：自动推断活性与 ADMET 列，生成匹配分子对（MMP）趋势与关键取代位点总结。
- **现代药物化学类似物设计**：内置 26 组 RDKit 反应变换，涵盖氮扫描（N-walk）、氟扫描（F-walk）、魔术甲基（Magic Methyl）、对苯环转 BCP 三维等排体、哌啶转吗啉、偕二甲基转氧杂环丁烷以及羧酸转四氮唑等生物电子等排替换。
- **Ketcher 人工交互闭环**：化学家可将 AI 建议结构载入 Ketcher 直接修改原子与化学键，实时查看描述符变化与合成可行性评估，并将反馈写入项目记忆。
- **一键导出报告与化合物**：支持将 SAR 简报与设计方案导出为 Markdown 或 Word（`.docx`），并支持按选中分子导出 CSV 或 SDF。
- **一键载入示例项目**：无需手动准备文件，打开首页点击即可体验内置的 42 个 ChEMBL MC4R/CYP3A4 真实化合物系列或 300 个模拟 SAR/ADMET 基准数据集。

## 快速开始

### 方式一：Docker Compose 一键启动

```bash
docker compose up --build
```

启动后打开 `http://localhost:5173`，点击首页 **Load ChEMBL MC4R Demo** 即可体验完整流程。

### 方式二：本地开发环境

```bash
python3 -m venv backend/.venv
source backend/.venv/bin/activate
pip install -r backend/requirements.txt

cd frontend && npm ci --legacy-peer-deps && cd ..
make dev
```

后端运行在 `http://localhost:8000`（健康检查 `GET /api/health`），前端运行在 `http://localhost:5173`。

## 内置示例数据集

| 数据集 ID | 文件路径 | 化合物数 | 说明 |
| :--- | :--- | ---: | :--- |
| `chembl_mc4r` | `sample_data/chembl_mc4r_cyp3a4_sar_admet.csv` | 42 | ChEMBL 真实 MC4R 活性与 CYP3A4 ADMET 系列 |
| `decoy_300` | `sample_data/decoy_sar_admet_300.csv` | 300 | 含 IC50、CLint、溶解度、Caco-2、hERG、CYP3A4 与 Ames 的模拟测试集 |
| `sar_quick` | `sample_data/sar_example_compounds.csv` | 6 | 轻量匹配分子对示例 |

注：`decoy_sar_admet_300.csv` 中的数值为用于功能测试的模拟数据，并非真实实验测定值。

## 测试与构建验证

```bash
make test
make build
```

## 相关项目

- [medchem-design-skills](https://github.com/yangsong0626/medchem-design-skills)：独立的 RDKit 药物化学分子设计技能包（N-walk、F-walk、生物电子等排体、环化、BRICS 骨架跃迁、环变换与连接链优化）。

## 开源协议

MIT 协议，详见 [LICENSE](LICENSE)。
