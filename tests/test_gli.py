import csv
import math
import unittest
from importlib.resources import files
from pathlib import Path
from unittest.mock import patch

from dash import dcc
from dashboard.figures import build_figure, build_svc_figure, has_svc_data
from dashboard.gli_panel import build_gli_panel, build_gli_ref_controls, build_plot_legend, is_simulated_patient
from spirometry_qc import run_all_patients
from spirometry_qc.gli import bronchodilator_response, classify, compare_phase, compare_report, severity


class GliTests(unittest.TestCase):
    def test_samples_against_installed_bowerman_tables(self):
        data = files("pyspiro.data")
        with (data / "bowerman_2022_splines.csv").open() as source:
            splines = {float(row["age"]): row for row in csv.DictReader(source, delimiter=";")}
        with (data / "bowerman_2022_coefficients.csv").open() as source:
            coefficients = {row["var"]: row for row in csv.DictReader(source, delimiter=";")}

        for filename, sex in (("BN001_normal.txt", "males"), ("BN002_copd.txt", "females")):
            report, = run_all_patients((Path("sample_data") / filename).read_text())
            gli = compare_report(report)
            age = report["patient"]["age"]
            height = report["patient"]["height_cm"]
            for phase in ("pre", "post"):
                for key, parameter in (("fev1", "FEV1"), ("fvc", "FVC"), ("fev1_fvc", "FEV1FVC")):
                    with self.subTest(filename=filename, phase=phase, index=key):
                        col = f"{parameter}_{sex}"
                        coefficients_at = {name: float(row[col]) for name, row in coefficients.items() if row[col]}
                        lms = splines[age]
                        l = coefficients_at["q0"]
                        if key == "fev1_fvc":
                            l += coefficients_at["q1"] * math.log(age)
                        m = math.exp(coefficients_at["a0"] + coefficients_at["a1"] * math.log(height)
                                     + coefficients_at["a2"] * math.log(age) + float(lms[col + "_Mspline"]))
                        s = math.exp(coefficients_at["p0"] + coefficients_at["p1"] * math.log(age)
                                     + float(lms[col + "_Sspline"]))
                        actual = gli[phase]["rows"][key]
                        value = report["phases"][phase]["report_values"][key]
                        self.assertEqual(actual["measured"], value)
                        self.assertAlmostEqual(actual["predicted"], m)
                        self.assertAlmostEqual(actual["lln"], m * (1 - 1.645 * l * s) ** (1 / l))
                        self.assertAlmostEqual(actual["z"], ((value / m) ** l - 1) / (l * s))
                        self.assertAlmostEqual(actual["percent"], round(100 * value / m, 2))

    def test_pattern_and_severity_boundaries(self):
        patient = {"age": 45, "height_cm": 172, "sex": "M"}
        phase = {"report_values": {"fev1": 3, "fvc": 4, "fev1_fvc": .75}}
        limits = {k: row["lln"] for k, row in compare_phase(patient, phase)["rows"].items()}
        self.assertEqual(compare_phase(patient, {"report_values": limits})["pattern"], "normal")
        for low, expected in (
            (("fev1_fvc",), "obstruction"),
            (("fvc",), "restriction"),
            (("fev1",), "prism"),
            (("fvc", "fev1_fvc"), "mixed"),
        ):
            with self.subTest(low=low):
                values = {key: math.nextafter(lln, 0) if key in low else lln for key, lln in limits.items()}
                self.assertEqual(compare_phase(patient, {"report_values": values})["pattern"], expected)
        for z, expected in ((-1.6451, "mild"), (-2.50, "mild"), (-2.501, "moderate"),
                            (-4, "moderate"), (-4.001, "severe")):
            self.assertEqual(severity({"below": True, "z": z}), expected)

    def test_missing_data_avoids_reference_calculation(self):
        patient = {"age": 45, "height_cm": 172, "sex": "M"}
        for edits, issue in (
            ({"age": None}, "age_missing"), ({"age": 2.9}, "age_range"),
            ({"age": 95.1}, "age_range"), ({"height_cm": None}, "height_missing"),
            ({"height_cm": 251}, "height_range"), ({"sex": "Unknown"}, "sex_missing"),
        ):
            with self.subTest(edits=edits), patch("spirometry_qc.gli._reference") as reference:
                result = compare_phase({**patient, **edits}, {"report_values": {"fev1": 2}})
                self.assertEqual({row["issue"] for row in result["rows"].values()}, {issue})
                self.assertIsNone(result["pattern"])
                reference.assert_not_called()
        with patch("spirometry_qc.gli._reference") as reference:
            rows = compare_phase(patient, {})["rows"]
            self.assertTrue(all(row["issue"] == "value_missing" for row in rows.values()))
            self.assertIsNone(classify(rows))
            reference.assert_not_called()

    def test_bronchodilator_response_is_strict_and_requires_a_pair(self):
        def phases(post):
            return {
                "pre": {"rows": {"fev1": {"measured": 2, "predicted": 3}}},
                "post": {"rows": {"fev1": {"measured": post, "predicted": 3}}},
            }

        self.assertFalse(bronchodilator_response(phases(2.3))["fev1"][1])
        self.assertTrue(bronchodilator_response(phases(2.301))["fev1"][1])
        self.assertFalse(bronchodilator_response(phases(2.2))["fev1"][1])
        self.assertEqual(bronchodilator_response({"pre": phases(2.4)["pre"]}), {})

    def test_plot_reference_band_is_single_phase_quiet_and_toggleable(self):
        report, = run_all_patients(Path("sample_data/BN001_normal.txt").read_text())
        gli = compare_report(report)
        pre_trial = next(t for t in report["trials"] if t["phase"] == "pre")
        post_trial = next(t for t in report["trials"] if t["phase"] == "post")
        visible = [pre_trial["trial_index"], post_trial["trial_index"]]

        fv_pre = build_figure(report, "flow-volume", visible, None, .75, lang="en", gli=gli, ref_visible=True, ref_phase="pre")
        vt_pre = build_figure(report, "volume-time", visible, None, .75, lang="en", gli=gli, ref_visible=True, ref_phase="pre")
        fv_post = build_figure(report, "flow-volume", visible, None, .75, lang="en", gli=gli, ref_visible=True, ref_phase="post")
        vt_post = build_figure(report, "volume-time", visible, None, .75, lang="en", gli=gli, ref_visible=True, ref_phase="post")
        fv_off = build_figure(report, "flow-volume", visible, None, .75, lang="en", gli=gli, ref_visible=False, ref_phase="pre")
        vt_off = build_figure(report, "volume-time", visible, None, .75, lang="en", gli=gli, ref_visible=False, ref_phase="pre")

        pre_fvc = gli["pre"]["rows"]["fvc"]
        post_fvc = gli["post"]["rows"]["fvc"]
        pre_fev1 = gli["pre"]["rows"]["fev1"]
        post_fev1 = gli["post"]["rows"]["fev1"]

        self.assertEqual(fv_pre.layout.yaxis.scaleanchor, "x")
        self.assertEqual(fv_pre.layout.yaxis.scaleratio, 0.5)
        self.assertIsNone(build_plot_legend(fv_pre, "fv-graph"))
        self.assertIsNone(build_plot_legend(vt_pre, "vt-graph"))
        self.assertFalse(any(shape.showlegend for shape in vt_pre.layout.shapes))
        self.assertFalse(any(shape.showlegend for shape in fv_pre.layout.shapes))
        self.assertFalse(any(
            trace.mode == "markers" and trace.marker.symbol in ("diamond-open", "triangle-down-open", "x")
            for fig in (fv_pre, vt_pre, fv_post, vt_post) for trace in fig.data
        ))
        self.assertFalse(any("PEF" in (ann.text or "") for fig in (fv_pre, vt_pre) for ann in fig.layout.annotations))

        pre_off = visible.index(pre_trial["trial_index"]) * .75
        post_off = visible.index(post_trial["trial_index"]) * .75
        self.assertTrue(any(
            shape.type == "rect" and shape.x0 == min(pre_fvc["lln"], pre_fvc["predicted"]) + pre_off
            and shape.x1 == max(pre_fvc["lln"], pre_fvc["predicted"]) + pre_off
            for shape in fv_pre.layout.shapes
        ))
        self.assertTrue(any(
            shape.type == "rect" and shape.x0 == min(post_fvc["lln"], post_fvc["predicted"]) + post_off
            and shape.x1 == max(post_fvc["lln"], post_fvc["predicted"]) + post_off
            for shape in fv_post.layout.shapes
        ))
        self.assertTrue(any(
            shape.type == "rect" and shape.y0 == pre_fev1["lln"] + pre_trial["volume_time"][0]["volume"]
            and shape.y1 == pre_fev1["predicted"] + pre_trial["volume_time"][0]["volume"]
            for shape in vt_pre.layout.shapes
        ))
        self.assertTrue(any(
            shape.type == "rect" and shape.y0 == post_fev1["lln"] + post_trial["volume_time"][0]["volume"]
            and shape.y1 == post_fev1["predicted"] + post_trial["volume_time"][0]["volume"]
            for shape in vt_post.layout.shapes
        ))
        self.assertFalse(any(shape.fillcolor == "rgba(52, 57, 67, 0.16)" for shape in fv_off.layout.shapes))
        self.assertFalse(any(shape.fillcolor == "rgba(52, 57, 67, 0.16)" for shape in vt_off.layout.shapes))
        self.assertFalse(any("GLI ·" in (ann.text or "") for ann in fv_off.layout.annotations))
        self.assertTrue(any(ann.text == "GLI · Pre" for ann in fv_pre.layout.annotations))
        self.assertTrue(any(ann.text == "GLI · Post" for ann in fv_post.layout.annotations))
        self.assertTrue(all(ann.font.size >= 11 for ann in fv_pre.layout.annotations if ann.text in ("LLN", "Pred", "FVC", "GLI · Pre")))
        self.assertTrue(all(ann.font.size >= 11 for ann in vt_pre.layout.annotations if ann.text in ("LLN", "FEV1 Pred", "GLI · Pre")))
        self.assertEqual(fv_pre.layout.annotations[0].text, "Flow (L/s)")
        self.assertEqual(vt_pre.layout.annotations[0].text, "Volume (L)")

    def test_table_a_and_ref_controls(self):
        from dash.development.base_component import Component

        def walk(node):
            if isinstance(node, (list, tuple)):
                for item in node:
                    yield from walk(item)
            elif isinstance(node, Component):
                yield node
                yield from walk(getattr(node, "children", None))

        def text_of(node):
            if node is None:
                return ""
            if isinstance(node, (str, int, float)):
                return str(node)
            if isinstance(node, (list, tuple)):
                return " ".join(text_of(item) for item in node)
            return text_of(getattr(node, "children", None))

        report, = run_all_patients(Path("sample_data/simulated_obstruction.txt").read_text())
        gli = compare_report(report)
        self.assertTrue(is_simulated_patient(report["patient"]))
        self.assertFalse(is_simulated_patient({"id": "SIMON"}))

        for lang, expected_title, expected_sim, expected_bdr in (
            ("vi", "Bảng so sánh chức năng hô hấp", "Dữ liệu mô phỏng", "Đáp ứng giãn phế quản"),
            ("en", "Lung function report", "Simulated data", "Bronchodilator response"),
        ):
            panel = build_gli_panel(report, gli, "batch:0", lang, ethnicity=5)
            self.assertEqual(panel.id, "gli-review-identity")
            nodes = list(walk(panel))
            self.assertFalse(any("gli-zchart" in (getattr(n, "className", "") or "") for n in nodes))
            self.assertTrue(any(getattr(n, "children", None) == expected_title for n in nodes))
            self.assertTrue(any(getattr(n, "className", "") == "gli-sim-badge" and n.children == expected_sim for n in nodes))
            table = next(n for n in nodes if "gli-report-table" in (getattr(n, "className", "") or ""))
            self.assertIn("has-post", table.className)
            tbody = table.children[1]
            self.assertEqual(
                [row.key for row in tbody.children],
                ["svc", "fvc", "fev1", "fev1_fvc", "fev1_svc", "fef25_75", "pef", "fef50_fif50"],
            )
            for no_ref_key in ("fev1_svc", "pef", "fef50_fif50"):
                row = next(r for r in tbody.children if r.key == no_ref_key)
                ref_cells = [c for c in row.children if "gli-td-ref" in (getattr(c, "className", "") or "")]
                self.assertEqual([c.children for c in ref_cells], ["—", "—"])
                self.assertTrue(all(getattr(c, "title", None) is None for c in ref_cells))

            low_cells = [n for n in walk(table) if "is-below-lln" in (getattr(n, "className", "") or "").split()]
            self.assertTrue(low_cells)
            for cell in low_cells:
                self.assertIn("▼", text_of(cell))
                self.assertTrue(any("sr-only" in (getattr(c, "className", "") or "") for c in walk(cell)))

            dd = next(n for n in walk(table) if isinstance(n, dcc.Dropdown))
            self.assertEqual(dd.value, 5)
            self.assertTrue(any("gli-svc-note" in (getattr(n, "className", "") or "") for n in nodes))
            summary = next(n for n in nodes if "gli-summary-line" in (getattr(n, "className", "") or ""))
            self.assertIn(expected_bdr, text_of(summary))
            self.assertTrue(any("gli-doctor" in (getattr(n, "className", "") or "") for n in nodes))

        pre_only, = run_all_patients(Path("sample_data/BN004_high_bev.txt").read_text())
        pre_gli = compare_report(pre_only)
        pre_nodes = list(walk(build_gli_panel(pre_only, pre_gli, "batch:1", "en")))
        pre_table = next(n for n in pre_nodes if "gli-report-table" in (getattr(n, "className", "") or ""))
        self.assertIn("is-single", pre_table.className)
        self.assertNotIn("Post", text_of(pre_table.children[0]))
        self.assertNotIn("Change", text_of(pre_table.children[0]))
        svc_row = next(r for r in pre_table.children[1].children if r.key == "svc")
        self.assertIn("No SVC data", text_of(svc_row))

        controls_on = list(walk(build_gli_ref_controls(gli, True, "pre", "vi")))
        self.assertTrue(any("gli-ref-phase-group" in (getattr(n, "className", "") or "") for n in controls_on))
        controls_off = list(walk(build_gli_ref_controls(gli, False, "pre", "vi")))
        self.assertFalse(any("gli-ref-phase-group" in (getattr(n, "className", "") or "") for n in controls_off))
        controls_single = list(walk(build_gli_ref_controls({"pre": gli["pre"]}, True, "pre", "en")))
        self.assertFalse(any("gli-ref-phase-group" in (getattr(n, "className", "") or "") for n in controls_single))

    def test_svc_and_fvc_volume_time_marks(self):
        sim, = run_all_patients(Path("sample_data/simulated_normal.txt").read_text())
        gli = compare_report(sim)
        self.assertTrue(has_svc_data(sim))
        svc_on = build_svc_figure(sim, 0, lang="en", gli=gli, ref_visible=True, ref_phase="pre")
        svc_off = build_svc_figure(sim, 0, lang="en", gli=gli, ref_visible=False, ref_phase="pre")
        self.assertTrue(any(ann.text == "VC Pred" for ann in svc_on.layout.annotations))
        self.assertTrue(any(ann.text == "LLN" for ann in svc_on.layout.annotations))
        self.assertFalse(any(ann.text == "VC Pred" for ann in svc_off.layout.annotations))
        self.assertTrue(any(ann.text == "GLI · Pre" for ann in svc_on.layout.annotations))

        vis = [t["trial_index"] for t in sim["trials"]]
        fv_on = build_figure(sim, "flow-volume", vis, None, 0, lang="en", gli=gli, ref_visible=True, ref_phase="pre")
        self.assertEqual(fv_on.layout.yaxis.scaleanchor, "x")
        self.assertEqual(fv_on.layout.yaxis.scaleratio, 0.5)
        self.assertTrue(any(min(t.y) < -1 for t in fv_on.data if t.mode == "lines"))
        fvc_band = next(s for s in fv_on.layout.shapes if s.type == "rect" and s.fillcolor == "rgba(52, 57, 67, 0.16)")
        self.assertLess(fvc_band.y1, -5.5)

        vt_on = build_figure(sim, "volume-time", vis, None, 0, lang="en", gli=gli, ref_visible=True, ref_phase="pre")
        self.assertTrue(any(ann.text == "FEV1 Pred" for ann in vt_on.layout.annotations))
        self.assertTrue(any(ann.text == "FVC Pred" for ann in vt_on.layout.annotations))
        vt_off = build_figure(sim, "volume-time", vis, None, 0, lang="en", gli=gli, ref_visible=False, ref_phase="pre")
        self.assertFalse(any(ann.text == "FVC Pred" for ann in vt_off.layout.annotations))

        no_svc, = run_all_patients(Path("sample_data/BN004_high_bev.txt").read_text())
        self.assertFalse(has_svc_data(no_svc))
        empty_svc = build_svc_figure(no_svc, 0, lang="en")
        self.assertFalse(empty_svc.layout.xaxis.visible)
        self.assertFalse(empty_svc.layout.yaxis.visible)

    def test_malformed_second_header_does_not_become_first_patients_post(self):
        group = "2,0@0,100@200\n"
        first = "45,172,BN001,Male,---\n" + group * 6
        for header in (" ,158,BN002,Female,---", "64,,BN002,Female,---", "64,158,BN002,,---",
                       "64,BN002,Female,---", "64,158,BN002,---"):
            with self.subTest(header=header):
                reports = run_all_patients(first + header + "\n" + group * 6)
                self.assertEqual(len(reports), 2)
                self.assertEqual(reports[0]["patient"]["id"], "BN001")
                self.assertEqual(set(reports[0]["phases"]), {"pre"})
                self.assertEqual(bronchodilator_response(compare_report(reports[0])), {})
                self.assertEqual(reports[1]["patient"]["id"], "BN002")
                self.assertTrue(reports[1]["patient"]["malformed_header"])
