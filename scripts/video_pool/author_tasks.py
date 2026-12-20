#!/usr/bin/env python3
"""Author one video-grounded CUA task spec per real tutorial video.

Each line of output `manifests/video_pool/tasks.jsonl` is bound to a distinct
evidence/video_pool/<video_id>.json (title, url, frames, OCR lines, timestamps).
Workflow steps, titles, UI terms, row identifiers and deliverables are derived
from that specific video's OCR evidence and software family. Inputs are practice
fixtures synthesized by build_tasks.py from the task's expected table.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EV = ROOT / "evidence" / "video_pool"
OUT = ROOT / "manifests" / "video_pool" / "tasks.jsonl"

STOP = set("""file edit view help help window image process analyze tools plugins results open save close
ok cancel yes no select selection add delete remove start stop run back next previous home settings
option options search find copy paste cut undo redo zoom fit reset apply export import load new
the and for with from this that your you are can will not all any use using used click here
data table plot graph figure report menu button panel window tab list item value default""".split())

CATS = {
    "imagej": {
        "label": "ImageJ/Fiji 图像定量分析", "software": "ImageJ/Fiji + LibreOffice Calc/Writer",
        "titles": ["ImageJ 图像分割与 ROI 定量测量", "Fiji 显微图像批处理与结果导出"],
        "goals": ["在 ImageJ/Fiji 中复现视频演示的图像预处理、阈值分割与 ROI 测量流程，清洗输入测量表并产出统计表、工作簿、报告和示意图。",
                  "按照视频中的 Fiji 操作路径完成图像校准、颗粒/ROI 分析及结果整理，输出可复核的表格、ODS、英文报告和 PNG 图。"],
        "actions": ["打开图像，执行 Image > Adjust > Threshold 调整阈值并用 Analyze Particles / ROI Manager 提取目标。",
                    "在 Analyze > Set Measurements 中勾选 Area、Mean、Shape descriptors 并应用到目标图像。",
                    "在 Analyze > Measure 或 Results 窗口中汇总测量值，按样本标签整理 ROI 计数与面积。",
                    "用 Process > Batch 或宏录制器对同类图像执行相同预处理，并核对输出 Results 表。",
                    "打开 ROI Manager 保存选区、检查重叠后测量平均灰度与面积。",
                    "在图像上叠加分区/测量轮廓并导出带标签的示意图。"],
        "cols": [["Sample", "ROI_Count", "Area_um2", "Mean_Intensity", "QC_Status"],
                 ["Image_ID", "Particles", "Mean_Area", "Signal_Score", "QC_Status"]],
        "csvs": ["imagej_roi_summary.csv", "fiji_particle_metrics.csv"], "sheet": "ROI_Summary",
        "extra": ["image_metadata.csv"],
    },
    "statistics": {
        "label": "生物统计与组间检验", "software": "GraphPad Prism / SPSS / RStudio / JASP + LibreOffice",
        "titles": ["统计软件组间比较与显著性报告", "生物统计数据清洗、检验与图表导出"],
        "goals": ["按视频演示在统计 GUI 软件中完成数据清洗、描述统计与组间检验，并把结果整理为统计表、ODS、英文报告和示意图。",
                  "复现视频中的统计建模/检验流程，核对组别、样本量、均值与 P 值后导出结构化结果与报告。"],
        "actions": ["在数据编辑器中核对分组变量与因变量，设置 Control 与 Treated 组并检查缺失值。",
                    "运行 Analyze > Compare means / t test / ANOVA（或 RStudio/JASP 对应菜单），读取检验统计量与 P 值。",
                    "在结果查看器中将 Mean、SD、N、P_Value 与显著性标记整理成表格。",
                    "检查正态性/方差齐性选项，若视频演示非参数检验则切换到 Mann-Whitney/Kruskal-Wallis。",
                    "生成带误差线的组间比较图并在图上标注显著性符号。",
                    "把结果复制到 LibreOffice Calc，建立汇总 Sheet 并导出工作簿。"],
        "cols": [["Group", "N", "Mean_SD", "P_Value", "Significance"], ["Comparison", "N", "Mean_SD", "P_Value", "Significance"]],
        "csvs": ["statistics_summary.csv", "group_comparison_results.csv"], "sheet": "Statistics",
        "extra": ["replicate_measurements.csv"],
    },
    "structural": {
        "label": "结构生物学可视化与测量", "software": "PyMOL / ChimeraX / VMD / Avogadro + LibreOffice",
        "titles": ["PyMOL 蛋白结构选择、着色与测量", "分子可视化软件结构检查与导出"],
        "goals": ["按视频演示在结构可视化 GUI 中加载 PDB、执行选择/着色/测量与视图设置，整理结构统计表并生成 ODS、报告和 PNG 图。",
                  "复现视频中的结构显示与选择命令，核对链、残基和配体信息后导出可复核的结果表与图件。"],
        "actions": ["加载 /home/cua/data/protein.pdb，在对象面板检查链 A/B 与 HETATM 配体记录。",
                    "使用 select / sequence 或鼠标选择指定残基，应用 cartoon、sticks 与按链着色。",
                    "执行 color、show/hide、set bg_rgb 等显示设置，并用测量工具记录关键距离/接触。",
                    "在 PyMOL/ChimeraX 命令行或 GUI 菜单中保存视图与结构选择，检查原子数/残基数。",
                    "将配体与结合位点放大显示，导出透明/白底高分辨率 PNG 图。",
                    "整理链、残基数与显示设置到表格，并在报告中记录具体选择命令。"],
        "cols": [["Structure", "Chain", "Residues", "Score", "QC_Status"], ["Selection", "Chain", "Residues", "Contact_Score", "QC_Status"]],
        "csvs": ["structure_selection_summary.csv", "pymol_inspection.csv"], "sheet": "Structure",
        "extra": ["protein.pdb"],
    },
    "docking": {
        "label": "分子对接与结合口袋分析", "software": "AutoDock Vina / PyRx / PyMOL + LibreOffice",
        "titles": ["分子对接结果整理与结合口袋复核", "PyRx/Vina 对接评分分析与可视化导出"],
        "goals": ["复现视频中的受体/配体准备、对接盒子设置与结果读取流程，整理对接构象评分表并导出工作簿、报告和图件。",
                  "按视频演示在对接 GUI 中检查结合位点与打分列表，筛选最佳 pose 并生成可核查交付物。"],
        "actions": ["载入 /home/cua/data/protein.pdb 检查受体链、移除水分子并确认结合口袋坐标。",
                    "在 Vina/PyRx 设置 grid box 与 exhaustiveness，选择配体并运行对接或读取已给出的打分表。",
                    "按 affinity 从低到高排序 pose，标记最佳构象与对应 RMSD/氢键数。",
                    "把最佳 pose 导入 PyMOL 查看结合口袋，调整 cartoon/sticks 显示并保存图像。",
                    "将各构象的 binding energy、口袋残基与筛选结果整理到表格。",
                    "在报告中写出对接参数、筛选阈值与最佳构象依据。"],
        "cols": [["Pose", "Affinity_kcal", "RMSD", "H_Bonds", "QC_Status"], ["Ligand", "Binding_Energy", "Pocket_Residues", "Score", "QC_Status"]],
        "csvs": ["docking_pose_summary.csv", "vina_ranked_results.csv"], "sheet": "Docking",
        "extra": ["protein.pdb"],
    },
    "cloning": {
        "label": "序列分析、克隆与进化树", "software": "SnapGene / Benchling / MEGA / BLAST / Jalview + LibreOffice",
        "titles": ["序列比对、克隆构建与进化分析整理", "NCBI/BLAST+MEGA 序列检查与导出"],
        "goals": ["按视频演示在序列/克隆 GUI 中检查 FASTA、执行比对或克隆模拟，整理序列特征表并输出 ODS、报告和 PNG 图。",
                  "复现视频中的序列导入、比对与进化树/载体查看操作，汇总序列长度、GC 与评分结果。"],
        "actions": ["在 SnapGene/Benchling/MEGA/Jalview 中导入 /home/cua/data/sequences.fasta 并查看序列名称与长度。",
                    "执行 Alignment（ClustalW/MUSCLE）或 BLAST 搜索，检查保守位点、gap 与匹配区域。",
                    "在克隆编辑器/载体图中定位酶切位点与插入片段，核对构建长度和方向。",
                    "构建或显示系统发育树/比对视图，调整分支/标签并记录 bootstrap 或相似度。",
                    "检查序列质量与重复/异常标签，将关键字段整理成结果表。",
                    "导出带标题与标签的示意图，并在报告中说明序列来源与处理步骤。"],
        "cols": [["Construct", "Method", "Length_bp", "GC_pct", "QC_Status"], ["Sequence", "Alignment_Score", "Length_bp", "GC_pct", "QC_Status"]],
        "csvs": ["sequence_construct_summary.csv", "alignment_metrics.csv"], "sheet": "Sequences",
        "extra": ["sequences.fasta"],
    },
    "network": {
        "label": "网络药理学与相互作用网络", "software": "Cytoscape / STRING + LibreOffice",
        "titles": ["Cytoscape/STRING 网络构建与拓扑整理", "蛋白互作网络筛选与模块分析"],
        "goals": ["按视频演示在 Cytoscape/STRING GUI 中导入节点边表、调整布局与筛选核心节点，整理拓扑指标并导出交付物。",
                  "复现视频中的网络导入、样式映射与 hub 筛选流程，输出网络统计表、ODS、报告和网络图。"],
        "actions": ["启动 Cytoscape/STRING，导入节点与边列表并检查网络节点数与边数。",
                    "应用 Style 映射（degree、color、size），选择合适布局并合并重叠节点。",
                    "使用 Analyze Network / CytoHubba 计算 Degree、Betweenness 与核心 hub 节点。",
                    "按连通度/评分筛选核心子网络，删除孤立节点并检查网络连通性。",
                    "保存布局与网络图，标注核心节点名称与筛选阈值。",
                    "将节点拓扑指标与筛选结果整理到 Summary Sheet。"],
        "cols": [["Node", "Degree", "Betweenness", "Score", "QC_Status"], ["Hub_Gene", "Degree", "Closeness", "Score", "QC_Status"]],
        "csvs": ["network_topology_summary.csv", "hub_genes.csv"], "sheet": "Network",
        "extra": ["edges.csv"],
    },
    "omics": {
        "label": "组学数据挖掘与富集分析", "software": "RStudio / Seurat / GSEA / GEO2R / Galaxy / cBioPortal + LibreOffice",
        "titles": ["转录组/单细胞数据筛选与富集分析", "GEO/Seurat 组学结果整理与报告"],
        "goals": ["按视频演示完成表达矩阵/单细胞对象的过滤、差异筛选或富集分析，整理基因指标表并输出 ODS、报告和图件。",
                  "复现视频中的组学 GUI 操作（GEO2R/Seurat/GSEA/Galaxy），核对阈值与基因列表后导出结果。"],
        "actions": ["在 RStudio/Seurat/GEO2R/Galaxy 中载入表达数据，检查样本名、分组与缺失值。",
                    "按 |log2FC| 与 adj.P.Val 阈值筛选差异基因/标记基因并检查火山图或热图。",
                    "对目标基因列表运行 GO/KEGG/GSEA 富集或通路排序，记录通路名与校正 P 值。",
                    "检查聚类/降维图（UMAP/t-SNE/PCA）的标签与分组颜色，调整显示参数。",
                    "把关键基因、倍数变化、P 值与通路整理成结果表。",
                    "导出热图/火山图/UMAP 图并整理分析报告。"],
        "cols": [["Gene", "Log2FC", "Adjusted_P", "Pathway", "Regulation"], ["Marker", "Log2FC", "Adjusted_P", "Cluster", "Regulation"]],
        "csvs": ["differential_genes_summary.csv", "enrichment_results.csv"], "sheet": "Omics",
        "extra": ["expression_matrix.csv"],
    },
    "flow": {
        "label": "流式细胞术门控与分析", "software": "FlowJo / 流式分析 GUI + LibreOffice",
        "titles": ["流式门控策略与群体比例统计", "FlowJo 补偿、设门与结果导出"],
        "goals": ["按视频演示在流式分析软件中完成散射门、双联体排除与荧光门控，整理群体比例表并输出工作簿、报告和图件。",
                  "复现视频中的补偿调整与层级门控流程，核对每级门内比例和质控标记。"],
        "actions": ["导入流式样本，打开 FSC/SSC 散点图并设置淋巴细胞/目标群体的多边形门。",
                    "在 FSC-A/FSC-H 图中排除双联体，检查单细胞群体比例。",
                    "打开荧光通道散点/直方图，设置阴阳性门并检查补偿矩阵。",
                    "在门控层级中添加目标亚群，读取各群体占父门的百分比与事件数。",
                    "调整坐标轴范围/阈值并导出代表性门控图。",
                    "把各样本的门控比例、事件数和 QC 状态整理成结果表。"],
        "cols": [["Sample", "Gate", "Cell_pct", "Events", "QC_Status"], ["Population", "Parent_Gate", "Percentage", "Events", "QC_Status"]],
        "csvs": ["flow_gating_summary.csv", "population_frequencies.csv"], "sheet": "FlowGating",
        "extra": ["image_metadata.csv"],
    },
    "pathology": {
        "label": "数字病理切片与细胞分割", "software": "QuPath / CellProfiler / Cellpose / ilastik + LibreOffice",
        "titles": ["数字化病理切片标注、分割与计数", "QuPath/CellProfiler 细胞定量分析"],
        "goals": ["按视频演示在病理/细胞分析 GUI 中加载图像或切片、绘制区域/训练分割并汇总阳性比例，导出统计表、工作簿、报告和图件。",
                  "复现视频中的细胞检测、分类与计数流程，检查阈值和掩膜后整理结果。"],
        "actions": ["打开图像/切片，检查染色通道、放大倍率与组织轮廓，必要时设置 scale。",
                    "使用 QuPath/CellProfiler/Cellpose/ilastik 绘制 ROI 或训练像素/目标分类器。",
                    "运行 Detect Cells / Cellpose 分割并检查掩膜、分离粘连细胞与过滤小碎片。",
                    "设置阳性阈值，统计阳性细胞比例、平均面积与每区域计数。",
                    "打开 Viewer/Overlay 查看分割轮廓并调整显示颜色/透明度。",
                    "把 ROI/样本的细胞计数、阳性比例与 QC 标记整理成结果表。"],
        "cols": [["Region", "Cell_Count", "Positive_pct", "Mean_Area", "QC_Status"], ["Sample", "Detected_Cells", "Stain_Score", "Positive_pct", "QC_Status"]],
        "csvs": ["cell_segmentation_summary.csv", "pathology_quantification.csv"], "sheet": "CellQuant",
        "extra": ["image_metadata.csv"],
    },
    "genomics": {
        "label": "基因组浏览器与变异解读", "software": "IGV / UCSC Genome Browser / Ensembl + LibreOffice",
        "titles": ["IGV/UCSC 基因组区间查看与变异整理", "基因组浏览器轨道配置与结果导出"],
        "goals": ["按视频演示在基因组浏览器中定位坐标、加载轨道/变异并检查基因结构，整理位点信息表并输出 ODS、报告和 PNG 图。",
                  "复现视频中的基因组导航、轨道设置与变异/覆盖度查看流程，导出可复核结果。"],
        "actions": ["在 IGV/UCSC/Ensembl 中选择参考基因组并导航到目标染色体坐标。",
                    "加载基因注释/BAM/VCF 轨道，调整可见轨道高度与颜色。",
                    "放大目标外显子/启动子区域，检查覆盖峰、变异位点与基因方向。",
                    "使用截图/保存视图功能记录关键区域并在表中记下坐标与基因名。",
                    "核对转录本、外显子编号与变异等位基因频率。",
                    "将位点坐标、基因、类型与评分整理成结果表。"],
        "cols": [["Locus", "Chromosome", "Position", "Score", "QC_Status"], ["Gene", "Transcript", "Variants", "Score", "QC_Status"]],
        "csvs": ["genomic_loci_summary.csv", "igv_track_notes.csv"], "sheet": "Genomics",
        "extra": ["reference_records.csv"],
    },
    "reference": {
        "label": "文献管理与引文整理", "software": "Zotero / EndNote + LibreOffice Calc/Writer",
        "titles": ["Zotero/EndNote 文献库整理与引文核对", "题录去重、字段补全与导出清单"],
        "goals": ["按视频演示在文献管理 GUI 中导入/去重题录、补全期刊信息并生成参考文献清单，输出表格、工作簿、报告和示意图。",
                  "复现视频中的文献筛选、PDF/笔记关联与引文插入操作，整理可核查的题录表。"],
        "actions": ["在 Zotero/EndNote 中导入参考记录，检查 Title、Author、Journal、Year 字段。",
                    "运行 Duplicate Items/查找重复，合并重复题录并保留完整字段。",
                    "按关键词/作者筛选文献，给目标条目添加标签与笔记。",
                    "在 Writer 中插入引文并选择参考文献样式，检查编号与作者年份。",
                    "导出题录为 CSV/RIS/BibTeX 并核对条目数量。",
                    "把题录字段与筛选状态整理到结果表。"],
        "cols": [["Reference", "Author", "Year", "Score", "QC_Status"], ["Citation_Key", "Journal", "Year", "Relevance", "QC_Status"]],
        "csvs": ["reference_library_clean.csv", "citation_screening.csv"], "sheet": "References",
        "extra": ["reference_records.csv"],
    },
    "figure": {
        "label": "科研图件编辑与排版", "software": "GIMP / Inkscape + LibreOffice",
        "titles": ["科研图像排版、标注与导出", "GIMP/Inkscape 图件清理与面板组合"],
        "goals": ["按视频演示在图像/矢量编辑软件中完成裁剪、分辨率调整、面板排版与标注，整理图件元数据表并输出交付物。",
                  "复现视频中的图层、文字标注与导出设置，生成可复核的图表清单与报告。"],
        "actions": ["打开图像/画布，检查分辨率、色彩模式并裁剪到目标区域。",
                    "建立图层/分组，调整缩放、对齐与面板间距。",
                    "添加文字标签、箭头/比例尺与统一字体颜色。",
                    "在导出对话框中设置 DPI、尺寸与背景，检查预览。",
                    "保存可编辑源文件并导出 PNG/SVG。",
                    "把面板编号、尺寸与导出参数整理到结果表。"],
        "cols": [["Panel", "Width_px", "Height_px", "DPI", "QC_Status"], ["Figure", "Layers", "Width_px", "DPI", "QC_Status"]],
        "csvs": ["figure_panel_specs.csv", "export_checks.csv"], "sheet": "FigureSpecs",
        "extra": ["source_records.csv"],
    },
    "imaging": {
        "label": "医学/显微影像三维重建", "software": "3D Slicer / ITK-SNAP / Horos / OHIF + LibreOffice",
        "titles": ["医学影像三维查看、分割与测量", "3D Slicer/ITK-SNAP 影像分割与体积统计"],
        "goals": ["按视频演示在医学影像 GUI 中载入数据、调整窗宽窗位、分割感兴趣区并测量体积，导出统计表、工作簿、报告和图件。",
                  "复现视频中的影像浏览、ROI/分割编辑与三维视图设置，核对测量结果。"],
        "actions": ["载入影像数据，选择正确模态/序列并检查方向标记与层厚。",
                    "调整窗宽窗位/阈值，使用 Threshold/Segment Editor 或区域生长创建分割。",
                    "编辑分割掩膜，检查边界并计算感兴趣区体积/面积。",
                    "切换多平面重建/3D 视图，设置透明度与颜色映射。",
                    "保存场景与截图，记录 ROI 名称和测量值。",
                    "把分割标签、体积与影像参数整理成结果表。"],
        "cols": [["Region", "Volume_mm3", "Area_mm2", "Score", "QC_Status"], ["Series", "Slice_Count", "ROI_Volume", "Score", "QC_Status"]],
        "csvs": ["imaging_volume_summary.csv", "segmentation_metrics.csv"], "sheet": "Imaging",
        "extra": ["image_metadata.csv"],
    },
    "qpcr": {
        "label": "qPCR 扩增曲线与相对定量", "software": "CFX Maestro / QuantStudio / qPCR 分析 GUI + LibreOffice",
        "titles": ["qPCR Ct 检查与 2^-ΔΔCt 相对定量", "扩增曲线质控、复孔合并与结果导出"],
        "goals": ["按视频演示检查扩增曲线/熔解曲线、设定阈值与内参基因，计算相对表达并输出统计表、工作簿、报告和图件。",
                  "复现视频中的 Ct 导出、复孔合并与 2^-ΔΔCt 分析流程，整理质控结果。"],
        "actions": ["导入 qPCR 结果表，检查目标基因、内参基因、样本分组与复孔 Ct。",
                    "在扩增曲线/熔解曲线视图中核对异常孔并标记 QC 失败复孔。",
                    "合并复孔均值，计算 ΔCt 与 ΔΔCt，再计算 2^-ΔΔCt 相对表达。",
                    "在结果表中检查异常值并设置 QC_Status 标记。",
                    "生成带误差线的相对表达柱状图。",
                    "把基因、样本、Ct 与相对表达量整理成结果表。"],
        "cols": [["Target", "Ct_Mean", "Relative_Expression", "Efficiency", "QC_Status"], ["Gene", "Sample_Group", "Delta_Ct", "Fold_Change", "QC_Status"]],
        "csvs": ["qpcr_relative_expression.csv", "ct_qc_summary.csv"], "sheet": "qPCR",
        "extra": ["replicate_measurements.csv"],
    },
    "database": {
        "label": "生物数据库检索与记录整理", "software": "UniProt / NCBI / Ensembl / PDB + LibreOffice",
        "titles": ["UniProt/NCBI/PDB 数据库检索与条目核对", "生物数据库记录筛选与导出清单"],
        "goals": ["按视频演示在数据库网页或客户端检索目标条目、筛选字段并核对 accession，整理记录表并输出 ODS、报告和 PNG 图。",
                  "复现视频中的检索式、过滤条件与条目详情查看流程，导出可追溯的数据库结果。"],
        "actions": ["打开 UniProt/NCBI/Ensembl/PDB，输入视频演示的检索关键词并查看结果列表。",
                    "使用物种/长度/复核状态等过滤器缩小结果，核对 accession 与条目名称。",
                    "进入目标条目详情页，记录推荐名称、基因、物种与关键字段。",
                    "将筛选结果加入集合/下载表格或复制到 LibreOffice Calc。",
                    "核对重复 accession 与字段缺失情况。",
                    "导出记录清单并在报告中写出检索式与筛选条件。"],
        "cols": [["Accession", "Entry_Name", "Organism", "Score", "QC_Status"], ["Query_ID", "Database", "Hits", "Score", "QC_Status"]],
        "csvs": ["database_records.csv", "search_hits_summary.csv"], "sheet": "Database",
        "extra": ["reference_records.csv"],
    },
    "data": {
        "label": "无代码数据流与统计分析", "software": "KNIME / Orange / LibreOffice Calc",
        "titles": ["KNIME/Orange 数据清洗与可视化工作流", "无代码数据流节点配置与结果导出"],
        "goals": ["按视频演示在 KNIME/Orange GUI 中构建数据导入、清洗、转换与可视化节点流，整理输出表并生成交付物。",
                  "复现视频中的节点连接、列类型设置与模型/图表检查流程，导出可核查结果。"],
        "actions": ["拖入 File/CSV Reader 节点并配置分隔符、列类型与缺失值处理。",
                    "连接 Filter/Deduplicate 节点，删除 Noise 占位行与重复记录。",
                    "添加 GroupBy/Statistics 或模型节点，检查输出表和特征统计。",
                    "连接 Scatter Plot/Box Plot 节点并设置颜色与坐标轴。",
                    "运行工作流并查看节点状态、日志与输出行数。",
                    "整理节点输出并导出结果表与图件。"],
        "cols": [["Record", "Mean_Value", "SD", "Score", "QC_Status"], ["Node_Output", "Rows", "Features", "Score", "QC_Status"]],
        "csvs": ["workflow_output_summary.csv", "data_profile.csv"], "sheet": "Workflow",
        "extra": ["source_records.csv"],
    },
    "western": {
        "label": "Western blot 条带定量", "software": "ImageJ + LibreOffice Western blot 分析",
        "titles": ["Western blot 条带灰度定量与内参归一化", "WB 图像背景扣除、条带测量与统计"],
        "goals": ["按视频演示在 ImageJ 中打开印迹图、扣除背景并测量条带灰度，以内参归一化后输出统计表、工作簿、报告和图件。",
                  "复现视频中的矩形选区、峰图测量与组间归一化流程，整理带质控标记的结果。"],
        "actions": ["打开印迹图像，检查曝光、裁剪边框并转换为 8-bit 灰度。",
                    "使用 Rectangle/Line 选区或 Plot Profile 测量目标条带与内参条带灰度。",
                    "用 Subtract Background 扣除局部背景，保存每个泳道的测量值。",
                    "计算 Target/Reference 比值并进行组内归一化。",
                    "检查饱和条带/异常泳道并标记 QC_Status。",
                    "生成归一化结果表与带标注的条带示意图。"],
        "cols": [["Band", "Target_Intensity", "Reference_Intensity", "Normalized_Ratio", "QC_Status"], ["Sample", "Band_Area", "Raw_Volume", "Normalized_Ratio", "QC_Status"]],
        "csvs": ["western_quantification.csv", "blot_densitometry.csv"], "sheet": "WesternBlot",
        "extra": ["image_metadata.csv"],
    },
    "chemistry": {
        "label": "化学结构绘制与性质整理", "software": "ChemDraw / Avogadro + LibreOffice",
        "titles": ["ChemDraw 结构绘制、命名与性质表导出", "分子结构检查与化学信息整理"],
        "goals": ["按视频演示绘制/导入分子结构、检查立体化学与分子式并整理属性表，导出工作簿、报告与结构示意图。",
                  "复现视频中的键线、电荷/立体标记与分子信息查看流程，核对结构字段。"],
        "actions": ["打开 ChemDraw/Avogadro，绘制或导入目标分子并检查元素、电荷与立体键。",
                    "使用 Structure to Name / Chemical Properties 查看分子式、分子量与 LogP 等字段。",
                    "调整键长、环平面与原子标签，检查是否存在断键或超价错误。",
                    "复制结构为图像并整理属性字段到结果表。",
                    "核对重复结构/盐形式并标记质控状态。",
                    "导出带标题的结构图与报告。"],
        "cols": [["Compound", "Formula", "MW", "LogP", "QC_Status"], ["Structure_ID", "Atoms", "Bonds", "Score", "QC_Status"]],
        "csvs": ["chemical_properties.csv", "structure_checks.csv"], "sheet": "Chemistry",
        "extra": ["reference_records.csv"],
    },
    "clinical": {
        "label": "临床研究数据管理与表单核对", "software": "OpenEMR / REDCap + LibreOffice Calc/Writer",
        "titles": ["临床表单录入、变量核对与导出", "临床队列数据清洗与统计表整理"],
        "goals": ["按视频演示在临床数据/表单 GUI 中录入或导入受试者记录、设置字段校验并导出分析表，输出工作簿、报告和图件。",
                  "复现视频中的表单设计/数据核对流程，检查缺失值与编码字典后整理结果。"],
        "actions": ["打开表单/项目，检查字段名、编码与必填规则。",
                    "录入或导入受试者记录，运行字段校验并定位缺失/超范围值。",
                    "按分组/访视整理记录，标记质控状态与异常条目。",
                    "导出数据字典与清洗后的分析表。",
                    "核对受试者编号唯一性与组间样本量。",
                    "生成汇总图与临床数据报告。"],
        "cols": [["Subject", "Visit", "Group", "Score", "QC_Status"], ["Site", "Enrolled", "Complete_Cases", "Score", "QC_Status"]],
        "csvs": ["clinical_analysis_table.csv", "form_qc_summary.csv"], "sheet": "ClinicalData",
        "extra": ["reference_records.csv"],
    },
    "microscopy": {
        "label": "显微镜控制与图像采集", "software": "Leica LAS X / NIS-Elements / cellSens / ZEN + LibreOffice",
        "titles": ["显微镜采集参数设置与图像元数据核对", "显微成像软件通道/曝光/Z-stack 配置"],
        "goals": ["按视频演示在显微镜控制软件中配置通道、曝光与对焦/Z-stack，采集或检查图像并整理元数据表，输出工作簿、报告和图件。",
                  "复现视频中的采集设置与图像浏览流程，核对标尺、分辨率与曝光字段。"],
        "actions": ["连接/打开显微镜控制软件，检查物镜倍率、通道与光路设置。",
                    "设置曝光时间、增益与白平衡，预览并避免过曝。",
                    "配置 Z-stack/时间序列或拼图参数并执行采集。",
                    "在图像查看器中检查比例尺、像素尺寸与通道合并图。",
                    "保存采集参数与代表性截图。",
                    "把通道、曝光、尺寸与图像质量整理成结果表。"],
        "cols": [["Channel", "Exposure_ms", "Resolution", "Score", "QC_Status"], ["Acquisition", "Stack_Slices", "Pixel_Size_um", "Score", "QC_Status"]],
        "csvs": ["microscopy_acquisition_log.csv", "image_metadata_summary.csv"], "sheet": "Microscopy",
        "extra": ["image_metadata.csv"],
    },
}


def nid(h: str, n: int) -> int:
    return int(hashlib.sha1(h.encode()).hexdigest()[:8], 16) % n


def clean_token(t: str) -> str:
    t = re.sub(r"\s+", "_", str(t).strip())
    t = re.sub(r"[^0-9A-Za-z_\u4e00-\u9fff.-]", "", t)
    return t.strip("._-")[:22]


def extract_ocr_info(ev: dict) -> tuple[list[str], str]:
    terms, seen = [], set()
    alltext = " ".join(ln for fr in ev.get("frames", []) for ln in fr.get("lines", []))
    m = re.search(r"[\w\u4e00-\u9fff\-]{2,32}\.(?:csv|xlsx|xls|fasta|fa|pdb|tif|tiff|png|jpg|sav|txt|zip|qv)", alltext)
    ocr_file = m.group(0) if m else ""
    for fr in ev.get("frames", []):
        for raw in fr.get("lines", []):
            line = re.sub(r"\s+", " ", str(raw)).strip()
            if not (2 <= len(line) <= 48):
                continue
            if re.match(r"^(https?://|www\.)", line.lower()):
                continue
            pieces = re.split(r"[|/›>·]+", line)
            for p in pieces:
                p = re.sub(r"\s+", " ", p).strip(" :.,;[]()")
                if not (2 <= len(p) <= 26):
                    continue
                if p.lower() in STOP or re.fullmatch(r"[\d.%+-]+", p):
                    continue
                letters = sum(ch.isalpha() for ch in p)
                if letters < 2:
                    continue
                c = clean_token(p)
                if not c or c.lower() in seen or c.lower() in STOP:
                    continue
                seen.add(c.lower()); terms.append(c)
                if len(terms) >= 40:
                    break
            if len(terms) >= 40:
                break
        if len(terms) >= 40:
            break
    return terms, ocr_file


def make_value(col: str, rng: random.Random, ctx: dict):
    c = col.lower()
    if c in ("qc_status", "status"):
        return rng.choice(["pass", "pass", "pass", "review"])
    if c in ("group", "regulation", "cluster"):
        if "regul" in c:
            return rng.choice(["Up", "Up", "Down"])
        return rng.choice(["Control", "Treated", "KO", "WT", "Dose_1", "Case"])
    if "p_value" in c or "adjusted_p" in c or c.endswith("_p"):
        v = round(10 ** (-rng.uniform(1.3, 4.0)), 4)
        ctx["p"] = v
        return v
    if c == "significance":
        p = ctx.get("p", 0.03)
        return "**" if p < 0.01 else ("*" if p < 0.05 else "ns")
    if "significance" in c:
        return rng.choice(["*", "**", "ns"])
    if "log2fc" in c or c == "delta_ct":
        return round(rng.uniform(-3.2, 3.2), 2)
    if "fold" in c or "relative_expression" in c:
        return round(rng.uniform(0.35, 3.8), 2)
    if "affinity" in c or "binding_energy" in c:
        return round(-rng.uniform(4.5, 10.5), 2)
    if "rmsd" in c:
        return round(rng.uniform(0.2, 3.5), 2)
    if "h_bonds" in c:
        return rng.randint(0, 7)
    if "length" in c:
        return rng.randint(220, 2400) if "bp" in c else rng.randint(80, 650)
    if "residues" in c:
        return rng.randint(80, 520)
    if "gc_pct" in c:
        return round(rng.uniform(36, 64), 1)
    if "chain" in c:
        return rng.choice(["A", "A", "B", "C"])
    if "year" in c:
        return rng.randint(2015, 2025)
    if "dpi" in c:
        return rng.choice([300, 300, 600])
    if "exposure" in c:
        return round(rng.uniform(15, 350), 1)
    if "ct_mean" in c or c == "ct":
        return round(rng.uniform(17.5, 31.0), 2)
    if "cell_pct" in c or "positive_pct" in c or "percentage" in c:
        return round(rng.uniform(4.0, 78.0), 1)
    if "area" in c and "mean" not in c:
        return round(rng.uniform(45, 620), 1)
    if "volume" in c:
        return round(rng.uniform(20, 1800), 1)
    if "intensity" in c:
        return round(rng.uniform(45, 235), 1)
    if "score" in c or "relevance" in c:
        return round(rng.uniform(0.55, 0.99), 3)
    if "betweenness" in c or "closeness" in c:
        return round(rng.uniform(0.01, 0.75), 3)
    if "degree" in c or "hits" in c or "rows" in c or "features" in c:
        return rng.randint(2, 48)
    if "n" == c or c == "events" or "count" in c or "hits" in c or "rows" in c or "cells" in c:
        return rng.randint(3, 240)
    if "mw" in c:
        return round(rng.uniform(110, 780), 2)
    if "logp" in c:
        return round(rng.uniform(-1.5, 5.8), 2)
    if "width" in c or "height" in c or "resolution" in c:
        return rng.choice([640, 852, 1024, 1280])
    if "method" in c:
        return rng.choice(["ClustalW", "MUSCLE", "BLAST", "Gibson", "GoldenGate"])
    if "pathway" in c:
        return rng.choice(["Apoptosis", "Cell_cycle", "Immune_response", "Metabolism", "Signal_transduction"])
    if "author" in c:
        return rng.choice(["Smith AB", "Zhang Y", "Wang L", "Chen X", "Lee J"])
    if "formula" in c:
        return rng.choice(["C8H9NO2", "C12H18N2O4", "C6H12O6", "C15H20O5"])
    return round(rng.uniform(0.5, 95.0), 2)


def build_spec(ev: dict, idx: int, difficulty: str) -> dict:
    vid = ev["video_id"]
    cat = ev.get("software", "general")
    if cat not in CATS:
        cat = "data"
    cfg = CATS[cat]
    h = hashlib.sha1(f"{vid}:{idx}".encode()).hexdigest()
    rng = random.Random(int(h[:12], 16))
    variant = nid(vid + ":v", 2)
    terms, ocr_file = extract_ocr_info(ev)
    if not terms:
        terms = [cat, f"Video_{vid[-4:]}"]
    off = int(h[:4], 16) % max(1, len(terms))
    picked_terms = [terms[(off + i) % len(terms)] for i in range(min(5, len(terms)))]
    # clean row identifiers from OCR terms (unique, meaningful)
    labels = []
    for t in terms:
        if len(t) >= 2 and not re.fullmatch(r"[0-9_.-]+", t):
            c = clean_token(t)
            if len(c) >= 2 and c not in labels and c.lower() not in STOP:
                labels.append(c)
    rng.shuffle(labels)
    n_rows = {"easy": 3, "medium": 4, "hard": 5}[difficulty]
    cols = cfg["cols"][variant]
    rows = []
    used = set()
    for i in range(n_rows):
        if i < len(labels) and labels[i] and labels[i] not in used:
            rid = labels[i]
        else:
            rid = f"{cat[:4].upper()}_{vid[-4:]}_{i+1}"
        rid = clean_token(rid) or f"Row_{i+1}"
        while rid in used:
            rid += f"_{i+2}"
        used.add(rid)
        ctx = {}
        vals = [rid]
        for c in cols[1:]:
            vals.append(str(make_value(c, rng, ctx)))
        rows.append(vals)
    rows.sort(key=lambda r: r[0].lower())
    # input fixtures
    csv_name = cfg["csvs"][variant]
    raw_name = csv_name.replace(".csv", "_raw.csv")
    inputs = [raw_name] + list(cfg["extra"])
    topic = (ev.get("title") or "科研软件教程").strip()
    title = f"{cfg['titles'][variant]}｜{topic[:22]}"
    goal = f"{cfg['goals'][variant]} 视频主题：{topic}。"
    csv_path = f"/home/cua/out/{csv_name}"
    ods_path = "/home/cua/out/analysis_workbook.ods"
    odt_path = "/home/cua/out/analysis_report.odt"
    png_path = "/home/cua/out/key_figure.png"
    json_path = "/home/cua/out/qc_audit.json"
    must = [rows[0][0], rows[-1][0], cols[1], cols[2]]
    for t in picked_terms[:2]:
        if t not in must:
            must.append(t)
    # ensure must tokens actually appear in CSV/ODS/ODT contents; OCR terms may not be in table.
    must = [m for m in must if m in {cell for r in rows for cell in r} or m in cols]
    if len(must) < 2:
        must = [rows[0][0], rows[-1][0]]
    if (ev.get("evidence_kind") or "frame_ocr") == "frame_ocr":
        ocr_note = f"视频 OCR 关键界面/字段：`{' / '.join(picked_terms)}`"
    else:
        ocr_note = f"视频标题/简介元数据关键词：`{' / '.join(picked_terms)}`"
    file_note = f"视频画面中出现的文件名/标识：`{ocr_file}`" if ocr_file else f"参考数据文件：`/home/cua/data/{raw_name}`"
    steps = [
        f"打开 `/home/cua/data/{raw_name}`，核对表头（{', '.join(cols)}）；删除第一列以 `Noise` 开头的占位行并去除重复行，按 `{cols[0]}` 升序整理。",
        f"启动 {cfg['software']}；对照{ocr_note}定位视频中演示的菜单、面板或按钮。",
        cfg["actions"][variant],
        cfg["actions"][variant + 1],
        cfg["actions"][variant + 2],
        f"在 GUI 中导出清洗后的结果到 `{csv_path}`（CSV，列顺序为 {', '.join(cols)}，至少 {n_rows} 行数据）。",
    ]
    if difficulty == "easy":
        steps.append(f"在 LibreOffice Writer 中撰写英文报告 `{odt_path}`，包含 Objective、Methods、Results、Conclusions 四节和结果表格，引用 {file_note}。")
        steps.append(f"在 LibreOffice 或绘图工具中制作并导出 `{png_path}`（PNG，至少 240x160），图内标注关键字段：{' / '.join(must)}。")
    elif difficulty == "medium":
        steps.append(f"在 LibreOffice Calc 中新建 ODS 工作簿 `{ods_path}`，Sheet 名 `{cfg['sheet']}`，放入清洗后的表格并保存。")
        steps.append(f"在 LibreOffice Writer 中撰写含四节标题、结果表和来源说明的英文报告 `{odt_path}`，表格数值与 CSV 一致。")
        steps.append(f"导出 `{png_path}`（PNG，至少 240x160），图中标注：{' / '.join(must)}。")
    else:
        steps.append(f"在 LibreOffice Calc 中新建 ODS 工作簿 `{ods_path}`，Sheet 名 `{cfg['sheet']}`，放入清洗后的表格并插入一张柱状图。")
        steps.append(f"在 LibreOffice Writer 中撰写含 Objective、Methods、Results、Conclusions 四节、结果表和来源视频说明的英文报告 `{odt_path}`。")
        steps.append(f"导出 `{png_path}`（PNG，至少 240x160），图中标注：{' / '.join(must)}。")
        steps.append(f"创建 JSON 审计文件 `{json_path}`，记录清洗后行数 {n_rows}、原始 Noise 行 `Noise` 已删除、来源视频 ID `{vid}` 和关键字段。")
    steps.append("逐项检查交付文件路径、格式、表头、图表与报告内容一致，确认所有文件已保存到 /home/cua/out/。")
    files = {}
    csv_text = "\n".join([",".join(cols)] + [",".join(r) for r in rows])
    files[csv_name] = csv_text
    if difficulty in ("medium", "hard"):
        files["analysis_workbook.ods"] = ""  # builder fills sheet rows from base csv
    files["analysis_report.odt"] = ""
    files["key_figure.png"] = ""
    if difficulty == "hard":
        audit = {"cleaned_rows": n_rows, "removed_noise": "Noise", "source_video": vid,
                 "fields": cols[:3], "status": "complete"}
        files["qc_audit.json"] = json.dumps(audit, ensure_ascii=False)
    spec = {
        "video_id": vid, "difficulty": difficulty, "title": title, "goal": goal,
        "category": cat, "software": cfg["software"], "steps": steps, "inputs": inputs,
        "files": files, "must": must, "sheet_name": cfg["sheet"], "chart": difficulty == "hard",
        "slug": f"{cfg['csvs'][variant].replace('.csv', '')}-{vid.lower()}",
        "task_id": f"vp-{idx:03d}-{cat}-{vid.lower().replace('bili_', 'b').replace('yt_', 'y')}",
    }
    return spec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", type=int, default=500)
    ap.add_argument("--out", default=str(OUT))
    args = ap.parse_args()
    evidence = []
    for p in sorted(EV.glob("*.json")):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            if not d.get("frames") or not d.get("video_id"):
                continue
            if sum(len(f.get("lines", [])) for f in d["frames"]) < 4:
                continue
            d["_file"] = p.name
            evidence.append(d)
        except Exception:
            continue
    # Deduplicate by video_id and rank quality; keep all YouTube first (platform diversity).
    by_id = {}
    for d in evidence:
        if d["video_id"] not in by_id:
            by_id[d["video_id"]] = d
    evidence = list(by_id.values())
    def q(d):
        return sum(len(f.get("lines", [])) for f in d["frames"]) + 0.2 * len(d.get("title", ""))
    yt = sorted([d for d in evidence if d.get("platform") == "youtube"], key=q, reverse=True)
    bl = sorted([d for d in evidence if d.get("platform") != "youtube"], key=q, reverse=True)
    selected = yt[: min(len(yt), 60)] + bl
    selected = selected[: args.target]
    if len(selected) < args.target:
        print(f"WARNING: only {len(selected)} valid evidence videos; generating that many")
    # Complexity ranking for balanced difficulty tiers
    cat_weight = {
        "reference": 1, "figure": 1, "database": 2, "data": 2, "microscopy": 3, "clinical": 3,
        "chemistry": 4, "western": 4, "genomics": 5, "network": 5, "qpcr": 6, "flow": 6,
        "imagej": 6, "statistics": 6, "cloning": 7, "structural": 8, "pathology": 8,
        "imaging": 8, "omics": 9, "docking": 9,
    }
    def complexity(d):
        w = cat_weight.get(d.get("software", "data"), 5)
        lines = sum(len(f.get("lines", [])) for f in d["frames"])
        return w * 100 + min(lines, 200) + (0.1 * nid(d["video_id"], 100))
    ranked = sorted(selected, key=complexity, reverse=True)
    n = len(ranked)
    n_hard = n // 3
    n_easy = n // 3
    n_med = n - n_hard - n_easy
    diffs = {}
    for i, d in enumerate(ranked):
        if i < n_hard:
            diffs[d["video_id"]] = "hard"
        elif i < n_hard + n_med:
            diffs[d["video_id"]] = "medium"
        else:
            diffs[d["video_id"]] = "easy"
    # Sort output by difficulty then category then video id for deterministic ordering
    order = {"easy": 0, "medium": 1, "hard": 2}
    out_order = sorted(selected, key=lambda d: (order[diffs[d["video_id"]]], d.get("software", ""), d["video_id"]))
    specs = [build_spec(d, i + 1, diffs[d["video_id"]]) for i, d in enumerate(out_order)]
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text("\n".join(json.dumps(s, ensure_ascii=False) for s in specs) + "\n", encoding="utf-8")
    print(json.dumps({
        "available_evidence": len(evidence),
        "selected_videos": len(selected),
        "platforms": Counter(d.get("platform") for d in selected),
        "difficulty": Counter(s["difficulty"] for s in specs),
        "categories": Counter(s["category"] for s in specs),
        "unique_videos": len({s["video_id"] for s in specs}),
        "out": str(args.out),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()