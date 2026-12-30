import unittest
from pathlib import Path

from spirometry_qc.config import Config
from spirometry_qc.gli import compare_phase, compare_report
from spirometry_qc.metrics import compute_trial_metrics
from spirometry_qc.parser import parse_multiple_patient_sessions
from spirometry_qc.pipeline import _extended_report_values, _svc_summary, run_all_patients


SAMPLES = Path(__file__).resolve().parents[1] / "sample_data"


class ExtendedIndicesTest(unittest.TestCase):
    def test_missing_header_terminator_breaks_svc_patient_assignment(self):
        raw = "\n".join([
            "40,175,A,M,---",
            "SVC,Pre,2,0@0,100@400",
            "41,165,B,F",
            "SVC,Post,2,0@0,100@310",
            "45,170,C,M,---",
            "SVC,Post,2,0@0,100@330",
        ])
        first, third = parse_multiple_patient_sessions(raw)
        self.assertEqual(first["patient"]["id"], "A")
        self.assertEqual(first["svc_trials"]["post"], [])
        self.assertEqual(third["patient"]["id"], "C")
        self.assertEqual(third["svc_trials"]["post"][0]["volume_time"][-1]["volume"], 3.3)

    def test_negative_flow_during_increasing_volume_does_not_end_expiration(self):
        points = [(0, 0), (0.01, -0.01), (0.5, 8), (4, 0)]
        trial = {"flow_volume_raw": [{"volume": x, "flow": y} for x, y in points]}
        metrics = compute_trial_metrics(trial, Config())
        self.assertEqual(metrics["pef"], 8)
        self.assertEqual(metrics["fvc"], 4)
        self.assertEqual(len(metrics["_fv_exp"]), 4)
        self.assertFalse(metrics["has_inspiratory_branch"])

        trial["flow_volume_raw"].extend([
            {"volume": 2, "flow": -4}, {"volume": 0, "flow": 0},
        ])
        metrics = compute_trial_metrics(trial, Config())
        self.assertEqual(metrics["pef"], 8)
        self.assertEqual(len(metrics["_fv_exp"]), 4)
        self.assertEqual(metrics["fivc"], 4)

    def test_svc_parser_rejects_malformed_blocks_and_keeps_patient_and_phase(self):
        raw = "\n".join([
            "SVC,Pre,2,0@0,10@450",
            "40,175,A,M,---",
            "2,0@0,10@999",
            "SVC,Pre,3,0@0,10@999",
            "SVC,Pre,2,0@0,10@999,20@999",
            "SVC,Pre,2,0@0,10@nan",
            "SVC,Pre,2,10@0,0@999",
            "SVC,Pre,2,0@0,10@999@0",
            "SVC,Wrong,2,0@0,10@999",
            "SVC,Post,Rejected,2,0@0,10@420",
            *["SVC,Pre,2,0@0,10@400"] * 8,
            "SVC,Pre,2,0@0,10@999",
            "SVC,Post,3,0@0,10@999",
            "41,165,B,F,---",
            "SVC,Post,2,0@0,10@310",
        ])
        first, second = parse_multiple_patient_sessions(raw)
        self.assertEqual(first["patient"]["id"], "A")
        self.assertEqual(len(first["groups"]), 1)
        self.assertEqual(len(first["svc_trials"]["pre"]), 8)
        self.assertEqual(first["svc_trials"]["pre"][-1]["volume_time"][-1]["volume"], 4)
        self.assertTrue(first["svc_trials"]["post"][0]["operator_rejected"])
        self.assertEqual(second["patient"]["id"], "B")
        self.assertEqual(len(second["svc_trials"]["pre"]), 0)
        self.assertEqual(second["svc_trials"]["post"][0]["volume_time"][-1]["volume"], 3.1)

    def test_svc_usable_range_and_repeatability(self):
        raw = "\n".join([
            "6,115,A,M,---",
            "SVC,Pre,2,0@10,10@210",
            "SVC,Pre,2,0@0,10@180",
            "SVC,Pre,Rejected,2,0@0,10@400",
            "SVC,Pre,1,0@200",
            "SVC,Pre,2,0@0,10@0",
            "SVC,Post,2,0@200,10@0",
        ])
        report, = run_all_patients(raw)
        pre = report["phases"]["pre"]
        self.assertEqual(pre["report_values"]["svc"], 2)
        self.assertEqual(pre["report_reasons"]["fev1_svc"], "fev1_unavailable")
        self.assertEqual(pre["svc"]["quality_assessment"], "technician")
        self.assertEqual([t["reason"] for t in pre["svc"]["trials"]],
                         [None, None, "operator_rejected", "insufficient_samples", "invalid_vital_capacity"])
        self.assertTrue(pre["svc"]["repeatability"]["pass"])
        self.assertAlmostEqual(pre["svc"]["repeatability"]["tolerance_l"], 0.2)
        self.assertFalse(_svc_summary(pre["svc"]["trials"], 7)["repeatability"]["pass"])
        post = report["phases"]["post"]["svc"]
        self.assertEqual(post["value"], 2)
        self.assertIsNone(post["repeatability"]["pass"])

    def test_inspiratory_metrics_and_expiratory_qc_are_independent(self):
        raw = (SAMPLES / "simulated_normal.txt").read_text()
        lines = raw.splitlines()
        for index in (1, 2, 3, 7, 8, 9):
            count, *points = lines[index].split(",")
            expiration = points[:int(count) - 41]
            lines[index] = ",".join([str(len(expiration)), *expiration])
        with_loop, = run_all_patients(raw)
        without_loop, = run_all_patients("\n".join(lines))
        for loop, exp in zip(with_loop["trials"], without_loop["trials"]):
            for key in ("pef", "fvc", "fev1", "bev", "t0", "fef25_75", "fef50"):
                self.assertEqual(loop["metrics"][key], exp["metrics"][key])
            self.assertEqual([c for c in loop["checks"] if c["criterion_key"] != "FIVC"],
                             [c for c in exp["checks"] if c["criterion_key"] != "FIVC"])
            self.assertAlmostEqual(loop["metrics"]["fivc"], loop["metrics"]["fvc"])
            self.assertIsNone(exp["metrics"]["fivc"])
        self.assertEqual(without_loop["report_reasons"]["fif50"], "no_inspiratory_branch")
        trial = {
            "flow_volume_raw": [{"volume": x, "flow": y} for x, y in
                                [(0, 0), (2, 4), (4, 0), (3, -2), (1, -4), (-0.5, 0)]],
            "volume_time_raw": [{"time": x, "volume": y} for x, y in enumerate(range(5))],
        }
        metrics = compute_trial_metrics(trial, Config())
        self.assertEqual(metrics["pef"], 4)
        self.assertEqual(metrics["fvc"], 4)
        self.assertEqual(metrics["fivc"], 4.5)
        self.assertEqual(metrics["fef25_75"], 1)
        self.assertEqual(metrics["fef50"], 4)
        self.assertEqual(metrics["fif50"], 3)
        self.assertAlmostEqual(metrics["fef50_fif50"], 4 / 3)

    def test_flow_selection_prefers_quality_and_does_not_substitute_another_trial(self):
        def trial(name, fev1, fvc, acceptable, mid, fif):
            return {"display_name": name, "rejected": False,
                    "fev1": {"value": fev1, "acceptable": acceptable, "usable": True},
                    "fvc": {"value": fvc, "acceptable": acceptable, "usable": True},
                    "metrics": {"pef": None, "fef25_75": mid, "fif50": fif,
                                "has_inspiratory_branch": fif is not None}}

        high = trial("high", 4, 5, False, 7, 4)
        low = trial("low", 2, 3, True, 3, 2)
        best = trial("best", 3, 4, True, 4, None)
        svc = {"value": 5, "trials": [{}]}
        values, reasons = _extended_report_values([high, low, best], svc)
        self.assertEqual(values["flow_trial"], "best")
        self.assertEqual(values["fef25_75"], 4)
        self.assertEqual(values["fev1_svc"], 3 / 5)
        self.assertIsNone(values["fif50"])
        self.assertEqual(reasons["fif50"], "no_inspiratory_branch")
        values, _ = _extended_report_values([high], svc)
        self.assertEqual(values["flow_trial"], "high")

    def test_extended_references_use_the_requested_models_and_ranges(self):
        patient = {"age": 45, "height_cm": 172, "sex": "M"}
        phase = {"report_values": {"svc": 4.5, "fef25_75": 3, "pef": 8,
                                   "fev1_svc": 0.8, "fef50_fif50": 2}}
        rows = compare_phase(patient, phase)["rows"]
        self.assertEqual(set(rows), {"fev1", "fvc", "fev1_fvc", "svc", "fef25_75"})
        self.assertIn("European ancestry only", rows["svc"]["reference"])
        self.assertAlmostEqual(rows["svc"]["predicted"], 5.08397, places=5)
        self.assertAlmostEqual(rows["fef25_75"]["predicted"], 3.45656, places=5)
        self.assertEqual(rows["fef25_75"]["ethnicity"], 5)
        for ethnicity in range(1, 5):
            row = compare_phase(patient, phase, ethnicity)["rows"]["fef25_75"]
            self.assertEqual(row["ethnicity"], ethnicity)
            self.assertNotEqual(row["predicted"], rows["fef25_75"]["predicted"])
        with self.assertRaises(ValueError):
            compare_phase(patient, phase, 6)
        for key, minimum, maximum in (("svc", 5, 80), ("fef25_75", 3, 90)):
            for age in (minimum - 0.01, maximum + 0.01):
                self.assertEqual(compare_phase({**patient, "age": age}, phase)["rows"][key]["issue"], "age_range")
            for age in (minimum, maximum):
                self.assertIn("predicted", compare_phase({**patient, "age": age}, phase)["rows"][key])

    def test_simulated_samples_cover_normal_obstruction_and_reduced_inspiratory_flow(self):
        for name, pattern in (("normal", "normal"), ("obstruction", "obstruction"),
                              ("low_inspiratory_flow", "normal")):
            report, = run_all_patients((SAMPLES / f"simulated_{name}.txt").read_text())
            comparisons = compare_report(report)
            self.assertEqual(set(comparisons), {"pre", "post"})
            for phase, results in report["phases"].items():
                self.assertEqual(comparisons[phase]["pattern"], pattern)
                self.assertTrue(results["svc"]["repeatability"]["pass"])
                values = results["report_values"]
                self.assertGreater(values["fif50"], 0)
                if name == "obstruction":
                    self.assertGreater(values["svc"] - values["fvc"], 0.4)
                if name == "low_inspiratory_flow":
                    self.assertGreater(values["fef50_fif50"], 5)
