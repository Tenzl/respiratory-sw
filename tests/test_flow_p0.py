import unittest
from pathlib import Path
from unittest.mock import patch

from dashboard import create_app
from dashboard.components import _extract_ratio_and_pef, build_grade_card, build_metrics_row
from dashboard.figures import build_figure
from spirometry_qc import Config, parse_multiple_patient_sessions, run_all_patients, run_quality_control
from spirometry_qc.metrics import compute_trial_metrics
from spirometry_qc.signal_processing import interpolate_volume_at_time
from test_dashboard import _collect_text, _find_by_id


class FlowP0Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw = (Path(__file__).resolve().parents[1] / "sample_data" / "all_patients.txt").read_text()
        cls.reports = {r["patient"]["id"]: r for r in run_all_patients(raw)}
        cls.first_trial = parse_multiple_patient_sessions(raw)[0]["trials"][0]

    def test_c1_marker_at_detected_sample(self):
        cases = [
            ("BN006", 0, "cough in first second", 2.09, 3.46),
            ("BN006", 2, "glottic closure", 2.92, 0.12),
            ("BN010", 1, "glottic closure", 2.13, 0.12),
        ]
        for patient, index, issue, x, y in cases:
            report = self.reports[patient]
            visible = [t["trial_index"] for t in report["trials"]]
            for offset in (0, 0.8):
                with self.subTest(patient=patient, index=index, offset=offset):
                    fig = build_figure(report, "flow-volume", visible, None, offset, lang="en")
                    name = report["trials"][index]["display_name"]
                    markers = [t for t in fig.data if t.mode == "markers"]
                    marker_index = next(
                        i for i, t in enumerate(markers)
                        if f", {name}<br>" in t.hovertext
                        and issue in t.hovertext.lower()
                    )
                    marker, box = markers[marker_index], fig.layout.shapes[marker_index]
                    self.assertAlmostEqual(marker.x[0], x + offset * index)
                    self.assertAlmostEqual(marker.y[0], y)
                    self.assertAlmostEqual((box.x0 + box.x1) / 2, marker.x[0])
                    self.assertAlmostEqual((box.y0 + box.y1) / 2, marker.y[0])

    def test_c2_flow_volume_axes_and_default_offset(self):
        app = create_app()
        with self.subTest("alignment"):
            self.assertEqual(_find_by_id(app.layout, "offset-slider").value, 0)
        for chart in ("flow-volume", "volume-time"):
            with self.subTest(chart=chart):
                figure = build_figure(self.reports["BN001"], chart, [0], None, 0)
                yaxis = figure.layout.yaxis
                self.assertEqual(yaxis.scaleanchor, "x" if chart == "flow-volume" else None)
                self.assertEqual(yaxis.scaleratio, 0.5 if chart == "flow-volume" else None)
                if chart == "flow-volume":
                    self.assertEqual(figure.layout.xaxis.constrain, "domain")
                    self.assertEqual(yaxis.constrain, "domain")

    def test_c3_fev1_includes_bev(self):
        metrics = compute_trial_metrics(self.first_trial, Config())
        vt = metrics["_vt"]
        expected = interpolate_volume_at_time(vt, metrics["t0"] + 1) - vt[0]["volume"]
        self.assertGreater(metrics["bev"], 0)
        self.assertAlmostEqual(metrics["fev1"], expected)

    def test_c4_back_extrapolation_at_pef(self):
        metrics = compute_trial_metrics(self.first_trial, Config())
        self.assertAlmostEqual(metrics["t0"], 0.20 - 0.50 / 6.81, places=6)
        self.assertAlmostEqual(metrics["bev"], 0.0596, places=4)

    def test_c5_reporting_repeatability_grades_and_status_by_phase(self):
        phases = self.reports["BN006"].get("phases", {})
        self.assertEqual(set(phases), {"pre", "post"})
        self.assertEqual(
            [(phase["grades"]["fev1"]["grade"], phase["grades"]["fvc"]["grade"],
              phase["session_status"]) for phase in phases.values()],
            [("E", "B", "USABLE_WITH_CAUTION"), ("A", "A", "PASS")],
        )
        self.assertIsNone(phases["pre"]["grades"]["fev1"]["best_diff"])
        self.assertIsNotNone(phases["post"]["grades"]["fev1"]["best_diff"])
        phases = self.reports["BN003"]["phases"]
        self.assertEqual([v["report_values"]["fvc"] for v in phases.values()], [4.10, 4.38])
        for lang, labels in (("vi", ("Trước thuốc", "Sau thuốc")), ("en", ("Pre", "Post"))):
            metrics = _collect_text(build_metrics_row(self.reports["BN003"], lang))
            grades = _collect_text(build_grade_card(self.reports["BN006"], lang))
            for label in labels:
                self.assertIn(label, metrics)
                self.assertIn(label, grades)
            self.assertIn("4.100", metrics)
            self.assertIn("4.380", metrics)

    def test_c6_rejected_trials_supply_neither_ratio_nor_pef(self):
        report = self.reports["BN010"]
        self.assertEqual([g["grade"] for g in report["grades"].values()], ["F", "F"])
        self.assertEqual(_extract_ratio_and_pef(report), (None, None, None, None))

    def test_c6_acceptable_over_usable_then_independent_maxima(self):
        def trial(index, fev1, fvc, pef, fev1_ok=False, rejected=False):
            return {
                "phase": "pre", "trial_index": index, "display_name": f"Pre {index + 1}",
                "fev1": {"value": fev1, "acceptable": fev1_ok, "usable": True},
                "fvc": {"value": fvc, "acceptable": False, "usable": True},
                "metrics": {"pef": pef}, "rejected": rejected, "errors": [],
            }

        trials = [
            trial(0, 2.0, 3.0, 5.0, fev1_ok=True),
            trial(1, 2.5, 3.5, 6.0),
            trial(2, 8.0, 9.0, 10.0, rejected=True),
        ]
        session = {"patient": {}, "trials": [{"index": i} for i in range(len(trials))]}
        with patch("spirometry_qc.pipeline.compute_trial_metrics",
                   side_effect=[{"fvc": t["fvc"]["value"]} for t in trials]), patch(
            "spirometry_qc.pipeline.classify_trial", side_effect=trials
        ):
            result = run_quality_control(session)["report_values"]
        self.assertEqual(result["fev1"], 2.0)
        self.assertEqual(result["fvc"], 3.5)
        self.assertAlmostEqual(result["fev1_fvc"], 2.0 / 3.5)
        self.assertEqual(result["pef"], 5.0)
