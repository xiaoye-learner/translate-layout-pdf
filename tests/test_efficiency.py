"""Exercise first-pass composition and the evidence required after repairs."""
import sys
import tempfile
import unittest
from pathlib import Path

import pymupdf as fitz

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from layoutpdf.contracts import Failure, check_translation, read, write
from layoutpdf.extract import prepare
from layoutpdf.inspection import prose_flags, review_plan
from layoutpdf.layout import Typesetter
from layoutpdf.pipeline import build, deliver, merge, review
from make_fixture import make_fixture
from test_pipeline import translate_document


class GenerationTests(unittest.TestCase):
    def test_low_roman_subscript_is_in_the_vector_asset(self):
        with tempfile.TemporaryDirectory() as folder:
            source, job = Path(folder) / "source.pdf", Path(folder) / "job"
            with fitz.open() as pdf:
                page = pdf.new_page(width=320, height=200)
                page.insert_text((25, 60), "The loss", fontsize=10)
                page.insert_text((70, 60), "L", fontname="tiit", fontsize=10)
                page.insert_text((76, 61.5), "BC", fontname="tiro", fontsize=7)
                page.insert_text((90, 60), "denotes an error.", fontsize=10)
                pdf.save(source)
            doc = prepare(source, job)
            self.assertEqual(len(doc["assets"]), 1)
            self.assertIn("denotes", doc["paragraphs"][0]["source"])
            self.assertNotIn("BC", doc["paragraphs"][0]["source"])
            with fitz.open(job / next(iter(doc["assets"].values()))["file"]) as asset:
                trace = asset[0].get_texttrace()
                self.assertEqual("".join(chr(c[0]) for s in trace for c in s["chars"]), "LBC")
                self.assertLess(trace[-1]["size"], trace[0]["size"])
                self.assertGreater(trace[-1]["chars"][0][2][1], trace[0]["chars"][0][2][1])

    def test_prose_check_excludes_references_and_flags_math_dense_english(self):
        text = "Let [[M0001]] denote the total number of tasks. We define the metric [[M0002]]."
        p = dict(id="body", source=text, translation=text, role="body")
        doc = dict(target_language="zh-CN", paragraphs=[
            p, dict(p, id="translated", translation="设[[M0001]]为任务总数，定义指标[[M0002]]。"),
            dict(p, id="heading", role="heading", source="References"),
            dict(p, id="reference"), dict(p, id="appendix", role="heading", source="Appendix"),
            dict(p, id="extra")])
        self.assertEqual(prose_flags(doc), ["body", "extra"])
        self.assertFalse(prose_flags(dict(doc, target_language="de")))

    def test_citation_cannot_move_past_math(self):
        p = dict(id="eq", source="As in [[P0002]], we define [[M0001]].")
        self.assertTrue(check_translation(p, "定义[[M0001]]，见[[P0002]]。"))
        self.assertFalse(check_translation(p, "参照[[P0002]]，定义[[M0001]]。"))

    def test_short_citation_wraps_with_both_brackets(self):
        with tempfile.TemporaryDirectory() as folder:
            source, job = Path(folder) / "source.pdf", Path(folder) / "job"
            make_fixture(source)
            doc = prepare(source, job)
            ts = Typesetter(doc)
            p = next(p for p in doc["paragraphs"] if p["source"].startswith("Visit"))
            p["translation"] = "实验结果与文献[[P0001]]相符。"
            p["tokens"]["[[P0001]]"]["text"] = "[14]"
            size = doc["styles"][p["style_id"]]["size"]
            width = ts.fonts["regular"].text_length("实验结果与文献[14", fontsize=size)
            p["bbox"] = [0, 0, width + .01, 120]
            items = ts.place(p, continuation=True)["placements"]
            line = "".join(it["text"] for it in items if it["line"] == 1)
            self.assertTrue(line.startswith("[14]"), line)

    def test_inline_math_shares_the_last_line_and_display_stays_separate(self):
        with tempfile.TemporaryDirectory() as folder:
            source, job = Path(folder) / "source.pdf", Path(folder) / "job"
            make_fixture(source)
            doc = prepare(source, job)
            p = next(p for p in doc["paragraphs"] if p["source"].startswith("The value"))
            p["translation"] = "数值取决于参数值[[M0001]]"
            ts = Typesetter(doc)
            size = doc["styles"][p["style_id"]]["size"]
            width = ts.fonts["regular"].text_length(p["translation"].split("[")[0], fontsize=size)
            p["bbox"] = [0, 0, width + .01, size * 8]
            def last_line():
                result = ts.place(p, continuation=True)
                self.assertFalse(result["overflow"])
                items = result["placements"]
                self.assertEqual(items[-1]["kind"], "math")
                self.assertEqual(items[-1]["line"], 1)
                self.assertEqual("".join(i.get("text","") for i in items), "数值取决于参数值")
                return [i["kind"] for i in items if i["line"] == 1]
            self.assertIn("text", last_line())
            doc["assets"][p["tokens"]["[[M0001]]"]["asset"]]["placement"] = "display"
            self.assertEqual(last_line(), ["math"])

    def test_mask_and_formula_only_lines_always_receive_detail(self):
        doc = dict(pages=[{}] * 30, assets={"m": dict(placement="inline", page=26)},
                   paragraphs=[], preserved=[], diagnostics=[
                       dict(code="parse/formula-vector-mask", subject=dict(page=29))])
        plan = dict(placements=[dict(kind="math", asset="m", page=26, paragraph="p", line=1)])
        selected = {r["page"]: r["reasons"] for r in review_plan(doc, plan)}
        self.assertIn("inline math on a separate line", selected[27])
        self.assertIn("source crop mask", selected[29])


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.job = self.root / "job"
        source = self.root / "source.pdf"
        make_fixture(source)
        doc = prepare(source, self.job)
        self.batch = self.root / "translation.json"
        write(self.batch, translate_document(doc))
        merge(self.job, self.batch)
        self.doc = read(self.job / "document.json")

    def test_column_boundary_prefers_a_nearby_comma_without_editing_prose(self):
        left = next(p for p in self.doc["paragraphs"] if p["source"].startswith("The left"))
        right = next(p for p in self.doc["paragraphs"] if p["source"].startswith("preserves"))
        left["translation"] = "左栏有一段文字，接着对这一问题作进一步讨论，"
        right["translation"] = "原意保持不变。本段到此结束。"
        plan = Typesetter(self.doc).compile()
        self.assertFalse(plan["diagnostics"], plan["diagnostics"])
        for p in (left, right):
            text = "".join(i["text"] for i in plan["placements"] if i["paragraph"] == p["id"])
            self.assertEqual(text, p["translation"])

    def test_missing_or_repeated_formula_rejected_before_render(self):
        first, second = [p for p in self.doc["paragraphs"] if "[[M0001]]" in p["tokens"]][:2]
        second["tokens"]["[[M0001]]"]["asset"] = first["tokens"]["[[M0001]]"]["asset"]
        plan = Typesetter(self.doc).compile()
        counts = [d["evidence"]["occurrences"] for d in plan["diagnostics"]
                  if d["code"] == "layout/formula-coverage"]
        self.assertCountEqual(counts, [0, 2])

    def test_local_repair_and_cached_images_still_require_a_new_decision(self):
        first = build(self.job)
        self.assertTrue(first["ok"], first["diagnostics"])
        report = review(self.job)
        cached = review(self.job)
        self.assertTrue(cached["reused_evidence"])
        self.assertEqual(cached["rendered_images"], 0)
        self.assertEqual(report["evidence_sha256"], cached["evidence_sha256"])
        review(self.job, "passed", "Synthetic protocol, initial version", report["evidence_sha256"])
        pid = next(p["id"] for p in self.doc["paragraphs"] if p["source"] == "A short paragraph.")
        write(self.batch, {pid: "这是另一段话。"})
        merge(self.job, self.batch)
        result = build(self.job)
        self.assertTrue(result["ok"], result["diagnostics"])
        new = review(self.job)
        self.assertEqual(new["changed_pages"], [1])
        self.assertIn("dual-144-p0001.png", new["inspect_files"])
        self.assertNotIn("dual-144-p0002.png", new["inspect_files"])
        with self.assertRaises(Failure):
            review(self.job, "passed", "Old snapshot", cached["evidence_sha256"])
        with self.assertRaises(Failure):
            deliver(self.job, self.root / "stale")
        review(self.job, "passed", "Synthetic protocol, changed first page", new["evidence_sha256"])
        image = Path(new["directory"]) / "mono-72-p0001.png"
        image.write_bytes(b"corrupt")
        with self.assertRaises(Failure):
            deliver(self.job, self.root / "corrupt")
        fresh = review(self.job)
        self.assertFalse(fresh["reused_evidence"])
        self.assertEqual(fresh["evidence_sha256"], new["evidence_sha256"])

    def test_full_mode_invalidates_a_focused_decision(self):
        build(self.job)
        focused = review(self.job)
        review(self.job, "passed", "Protocol test, focused", focused["evidence_sha256"])
        full = review(self.job, full=True)
        self.assertIn("mono-144-p0002.png", full["inspect_files"])
        self.assertIn("dual-72-p0002.png", full["inspect_files"])
        self.assertNotEqual(focused["evidence_sha256"], full["evidence_sha256"])
        with self.assertRaises(Failure):
            deliver(self.job, self.root / "unreviewed-full")
        review(self.job, "passed", "Protocol test, full", full["evidence_sha256"])
        deliver(self.job, self.root / "full")
        self.assertTrue((self.root / "full" / "complete.json").is_file())
