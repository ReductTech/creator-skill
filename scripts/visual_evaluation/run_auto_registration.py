"""Independent automatic point selection, registration and pixel comparison CLI."""

import argparse
from hashlib import sha256, file_digest
import json
from pathlib import Path

import pymupdf
from playwright.sync_api import Error as PlaywrightError

if not __package__:
    import sys
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
    __package__="scripts.visual_evaluation"

from .automatic_registration import build_candidates, estimate_registration
from .common import new_output, pdf_arguments, write_json
from .coordinate_normalizer import normalize_pair
from .element_matcher import match_elements
from .html_extractor import extract_html, html_arguments
from .pdf_extractor import extract_pdf
from .registration_visuals import correspondence_image, pixel_products, write_point_table

DEFAULT_CONFIG=Path(__file__).with_name("registration_config.json")


def file_hash(path):
    with Path(path).open("rb") as stream:
        return file_digest(stream,"sha256").hexdigest()


def load_config(path):
    config=json.loads(Path(path).read_text(encoding="utf-8"))
    if config.get("schema_version")!=1:
        raise ValueError("Unsupported registration config version")
    if config["render"]["pixels_per_pt"]<=0 or config["render"]["device_scale_factor"]<=0:
        raise ValueError("Render scales must be positive")
    if any(n<1 for n in config["selection"]["grid"]) or config["selection"]["max_per_cell"]<1:
        raise ValueError("Selection grid and cell capacity must be positive")
    if config["ransac"]["min_points"]<2 or config["ransac"]["residual_tolerance_fraction_diagonal"]<=0:
        raise ValueError("Consensus thresholds must be positive and need at least two points")
    if config["score"]["visible_union_threshold"]!=255:
        raise ValueError("This implementation scores the union of all nonwhite pixels at threshold 255")
    return config


def run_auto_registration(pdf,page_number,bbox,html,output,*,selector="svg",config_path=DEFAULT_CONFIG,
                          viewport=None,device_scale_factor=None,timeout_ms=None,wait_for=None,confirmation=None):
    config=load_config(config_path)
    config_bytes=Path(config_path).read_bytes()
    effective=json.loads(config_bytes)
    render=effective["render"]
    viewport=viewport or tuple(render["viewport"])
    device_scale_factor=device_scale_factor or render["device_scale_factor"]
    timeout_ms=timeout_ms or render["timeout_ms"]
    if device_scale_factor<=0 or min(viewport)<=0 or timeout_ms<=0:
        raise ValueError("Viewport, DPR and timeout must be positive")
    render.update(viewport=list(viewport),device_scale_factor=device_scale_factor,timeout_ms=timeout_ms)
    pdf=Path(pdf).resolve(strict=True)
    source_hash=file_hash(pdf)
    html_path=None if str(html).startswith(("http://","https://")) else Path(html).resolve(strict=True)
    target_hash=file_hash(html_path) if html_path else None
    with new_output(output) as folder:
        source=extract_pdf(pdf,page_number,bbox,folder,require_figure_bbox=True)
        target=extract_html(str(html),folder,selector=selector,viewport=viewport,
                            device_scale_factor=device_scale_factor,timeout_ms=timeout_ms,
                            wait_for=wait_for,full_document_screenshot=True)
        normalize_pair(source,target)
        matches=match_elements(source,target)
        candidates=build_candidates(source,target,matches,effective)
        width=source["figure"]["normalization"]["width"]
        height=source["figure"]["normalization"]["height"]
        approved=None
        if confirmation is not None:
            approved_data=json.loads(Path(confirmation).read_text(encoding="utf-8"))
            if approved_data.get("source_sha256")!=source_hash or approved_data.get("target_sha256")!=target_hash:
                raise ValueError("Pair confirmation hashes must match the PDF and HTML inputs")
            approved=approved_data.get("pair_ids")
            if not isinstance(approved,list):
                raise ValueError("Confirmation requires a pair_ids array")
        registration=estimate_registration(candidates,width,height,effective,confirmed_ids=approved)
        registration.update(
            config_sha256=sha256(config_bytes).hexdigest(),
            input_source={"pdf":str(pdf),"pdf_sha256":source_hash,"page":page_number,
                          "bbox":source["figure"]["bbox"],"html":str(html_path) if html_path else str(html),
                          "html_sha256":target_hash,"selector":selector},
            candidate_count=len(candidates["pairs"]),
            reliable_candidate_count=sum(p["candidate_status"]=="reliable" for p in candidates["pairs"]),
            effective_config=effective,
            pixel_evaluation=None,
            status_label="配准待核验" if registration["status"]=="registration_pending_verification" else "已配准",
        )
        registration["render_issues"]=target["issues"]
        if target["issues"]:
            registration["status"]="registration_pending_verification"
            registration["status_label"]="配准待核验"
            registration["reasons"].append("renderer_reports_issues")
        # Both pixel products use the very same PDF/HTML raster pair after this one matrix.
        with pymupdf.open(pdf) as doc:
            page=doc[page_number-1]
            page.get_pixmap(matrix=pymupdf.Matrix(render["pixels_per_pt"],render["pixels_per_pt"]),
                           clip=pymupdf.Rect(source["figure"]["display_bbox"]),alpha=False).save(folder/"pdf-rendered.png")
        if registration["status"]!="registration_pending_verification":
            registration["pixel_evaluation"]=pixel_products(source,target,registration["matrix"],folder,effective)
        correspondence_image(source,target,candidates,registration,folder,effective,
                             pending=registration["status"]=="registration_pending_verification")
        write_point_table(folder/"correspondence-points.csv",candidates)
        for name,document in (("pdf_elements",source),("html_elements",target),("matches",matches),
                              ("registration_candidates",candidates),("registration",registration)):
            write_json(folder/(name+".json"),document)
        write_json(folder/"registration_config.json",effective)
        write_summary(folder,registration,candidates)
        if file_hash(pdf)!=source_hash or (html_path and file_hash(html_path)!=target_hash):
            raise ValueError("Input changed during extraction and rendering")
    return registration


def write_summary(folder,registration,candidates):
    status=registration["status_label"]
    pixel=registration["pixel_evaluation"]
    lines=["# 自动配准结果", "", status, "",
           f"配置 SHA-256 为 `{registration['config_sha256']}`。程序发现 {registration['candidate_count']} 组候选，"
           f"{registration['reliable_candidate_count']} 组通过配对条件。选点 {len(registration['selected_pair_ids'])} 组，"
           f"采用 {len(registration['adopted_pair_ids'])} 组。", ""]
    if pixel:
        lines.extend([f"RGB 试验分为 {pixel['score']:.6f}/100。所有 Figure 像素参与差分，"
                      "分数分母为两图非白像素并集。", "",
                      f"HTML 文档 CSS 坐标到 PDF Figure pt 的矩阵为 `{registration['matrix']}`。", "",
                      "[带点叠图](overlay-points.png) · [热力图](heatmap.png) · [点位表](correspondence-points.csv)", ""])
    else:
        lines.extend(["配准尚待核对，当前不计算像素分数。", "",
                      "原因记录为 `"+", ".join(registration["reasons"])+"`。", "",
                      "[候选配对图](candidate-pairs.png) · [点位表](correspondence-points.csv)", ""])
    lines.extend(["| 编号 | 标签 | PDF 框 ID | HTML 框 ID | 是否采用 | 横纵偏差 pt |",
                  "| --- | --- | --- | --- | --- | --- |"])
    for p in candidates["pairs"]:
        if not p["selected"]:continue
        offset=p.get("offset_pt")
        text=p["text"].replace("|","／").replace("\n"," ")
        lines.append(f"| {p.get('annotation_number','')} | {text} | {' '.join(p['source_frame_ids'])} | "
                     f"{' '.join(p['target_frame_ids'])} | {p['use_status']} | {offset} |")
    lines.extend(["", "其余可靠配对、未采用原因、不确定候选和上下文证据保存在 registration_candidates.json。"
                  "可靠性状态针对配准证据，RGB 分数仍受光栅化、重采样和非白像素分母影响。"])
    (Path(folder)/"registration-report.md").write_text("\n".join(lines)+"\n",encoding="utf-8")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    pdf_arguments(parser);html_arguments(parser)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--config",type=Path,default=DEFAULT_CONFIG)
    parser.add_argument("--confirm-pairs",type=Path,help="Human-confirmed pair_ids with matching input SHA-256 values")
    # The bundled config supplies render defaults. Explicit CLI values apply to every input in a comparison.
    parser.set_defaults(viewport=None,device_scale_factor=None,timeout_ms=None,selector="svg")
    args=parser.parse_args()
    try:
        result=run_auto_registration(args.pdf,args.page,args.bbox,args.html,args.output,selector=args.selector,
             config_path=args.config,viewport=args.viewport,device_scale_factor=args.device_scale_factor,
             timeout_ms=args.timeout_ms,wait_for=args.wait_for,confirmation=args.confirm_pairs)
    except (OSError,ValueError,RuntimeError,PlaywrightError) as error:
        parser.exit(2,f"{error}\n")
    score=result["pixel_evaluation"]
    print(json.dumps({"output":str(args.output.resolve()),"status":result["status"],
        "candidate_count":result["candidate_count"],"selected_count":len(result["selected_pair_ids"]),
        "adopted_count":len(result["adopted_pair_ids"]),"matrix":result["matrix"],
        "score":score["score"] if score else None,"reasons":result["reasons"]},ensure_ascii=True))


if __name__=="__main__":
    main()
