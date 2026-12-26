"""Visual evidence for a single verified build, with optional prior-page comparisons."""
from collections import defaultdict

import pymupdf as fitz
from PIL import Image

from .contracts import Failure, digest, issue, object_digest, read, write
from .inspection import review_plan


def _basis(receipt):
    return {key: receipt[key] for key in ("source_document_sha256", "engine_sha256",
                                          "layout_sha256", "snapshot_sha256", "preflight")}


def _verify(directory, receipt, evidence, expected):
    if (not expected or object_digest(evidence) != expected or evidence.get("basis") != _basis(receipt)
            or evidence.get("artifacts") != receipt["artifacts"] or not evidence.get("images")):
        raise Failure([issue("review/evidence-required", "review", {},
                             ["inspect the current evidence and supply its hash"])])
    for name, checksum in evidence["images"].items():
        path = directory / name
        if path.name != name or not path.is_file() or digest(path) != checksum:
            raise Failure([issue("review/evidence-changed", name, {})])


def verify_decision(directory, receipt, record):
    if (record.get("status") != "passed" or record.get("artifact_hashes") != receipt["artifacts"]
            or not (directory / "evidence.json").is_file()):
        raise Failure([issue("delivery/review-required", str(directory), {},
                             ["inspect and record the current visual review"])])
    _verify(directory, receipt, read(directory / "evidence.json"), record.get("evidence_sha256"))


def record_decision(directory, receipt, status, notes, evidence_hash):
    if status not in {"passed", "failed"} or not notes or not notes.strip() or not (directory / "evidence.json").is_file():
        raise Failure([issue("review/evidence-required", "review", {},
                             ["supply specific observations and the current evidence hash"])])
    evidence = read(directory / "evidence.json")
    _verify(directory, receipt, evidence, evidence_hash)
    record = dict(status=status, notes=notes, artifact_hashes=receipt["artifacts"], evidence_sha256=evidence_hash,
                  pages=list(range(1, receipt["page_count"] + 1)), detail_pages=evidence["detail_pages"],
                  changed_pages=evidence["changed_pages"], mode=evidence["mode"])
    write(directory / "review.json", record)
    return record


def _prior(directory, receipt, document):
    """Failed, stale, preflight or other-source reviews cannot narrow inspection."""
    if receipt["preflight"]:
        return {}
    for path in sorted(directory.parent.glob("build-*/review.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        if path.parent == directory or path.parent.is_symlink():
            continue
        try:
            record = read(path)
            old = read(path.parent / "evidence.json")
            basis = old["basis"]
            if (record.get("status") == "passed" and record["evidence_sha256"] == object_digest(old)
                    and record["artifact_hashes"] == old["artifacts"] and not basis["preflight"]
                    and basis["engine_sha256"] == receipt["engine_sha256"]
                    and old["structure_sha256"] == document["structure_sha256"]):
                return old
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return {}


def _page_keys(document, plan):
    # A translation or a subpixel move can change while the 72-DPI preview
    # stays identical. Compare both the laid-out content and the preview.
    pages = defaultdict(list)
    for p in document["paragraphs"]:
        pages[p["page"]].append((p["id"], p["translation"]))
    for item in plan["placements"]:
        pages[item["page"]].append(item)
    return [object_digest(pages[i]) for i in range(len(document["pages"]))]


def _render(directory, artifact, kind, full, selected=()):
    images = {}
    with fitz.open(directory / artifact["file"]) as pdf:
        resolutions = (72, 144) if full else ((72,) if kind == "mono" else (144,))
        for dpi in resolutions:
            sheets = full or kind == "mono"
            thumbs = []
            for index in range(len(pdf)):
                if not sheets and index + 1 not in selected:
                    continue
                pix = pdf[index].get_pixmap(dpi=dpi, alpha=False)
                name = f"{kind}-{dpi}-p{index + 1:04d}.png"
                pix.save(directory / name)
                images[name] = digest(directory / name)
                if not sheets:
                    continue
                image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                image.thumbnail((480, 640))
                thumbs.append(image)
                if len(thumbs) == 6 or index == len(pdf) - 1:
                    sheet = Image.new("RGB", (960, 660 * ((len(thumbs) + 1) // 2)), "#dddddd")
                    for j, im in enumerate(thumbs):
                        sheet.paste(im, ((j % 2) * 480, (j // 2) * 660))
                    name = f"{kind}-{dpi}-sheet-{index // 6 + 1}.png"
                    sheet.save(directory / name)
                    images[name] = digest(directory / name)
                    thumbs.clear()
    return images


def _summary(directory, evidence, reused):
    key = object_digest(evidence)
    status = "pending"
    if (directory / "review.json").is_file():
        record = read(directory / "review.json")
        if record.get("evidence_sha256") == key:
            status = record["status"]
    return dict(directory=str(directory), evidence_sha256=key, visual_review=status,
                contact_sheets=[name for name in evidence["images"] if "sheet" in name],
                detail_pages=evidence["detail_pages"], changed_pages=evidence["changed_pages"],
                detail_plan=evidence["detail_plan"], rendered_images=0 if reused else len(evidence["images"]),
                inspect_files=evidence["inspect_files"], reused_evidence=reused)


def render_evidence(directory, receipt, full):
    dest = directory / "evidence.json"
    mode = "full" if full else "focused"
    if dest.is_file():
        try:
            existing = read(dest)
            if existing.get("mode") == mode and existing.get("basis") == _basis(receipt):
                _verify(directory, receipt, existing, read(directory / "evidence-hash.json")["sha256"])
                return _summary(directory, existing, True)
        except (Failure, OSError, ValueError, KeyError, TypeError):
            pass
    document = read(directory / "document.json")
    plan = read(directory / "layout.json")
    details = review_plan(document, plan)
    pages = set(range(1, receipt["page_count"] + 1))
    prior = _prior(directory, receipt, document)
    keys = _page_keys(document, plan)
    selected = set(pages) if full else {r["page"] for r in details}
    images = _render(directory, receipt["artifacts"]["mono"], "mono", full)
    changed = {p for p in pages if prior.get("images", {}).get(f"mono-72-p{p:04d}.png") !=
               images[f"mono-72-p{p:04d}.png"] or prior.get("page_keys", [])[p-1:p] != keys[p-1:p]}
    if prior:
        selected.update(changed)
    images.update(_render(directory, receipt["artifacts"]["dual"], "dual", full, selected))
    if full:
        inspect_files = list(images)
    else:
        inspect_files = [name for name in images if "sheet" in name and
                         prior.get("images", {}).get(name) != images[name]]
        for p in sorted(selected):
            name = f"dual-144-p{p:04d}.png"
            if p in changed or prior.get("images", {}).get(name) != images[name]:
                inspect_files.append(name)
    evidence = dict(artifacts=receipt["artifacts"], images=images, pages=receipt["page_count"],
                    basis=_basis(receipt), structure_sha256=document["structure_sha256"],
                    page_keys=keys, detail_plan=details, detail_pages=sorted(selected),
                    changed_pages=sorted(changed), mode=mode, inspect_files=inspect_files,
                    prior_evidence_sha256=object_digest(prior) if prior else None)
    write(dest, evidence)
    write(directory / "evidence-hash.json", {"sha256": object_digest(evidence)})
    return _summary(directory, evidence, False)
