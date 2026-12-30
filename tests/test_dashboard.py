import re
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from dash import dcc, html, no_update
from dash.development.base_component import Component

import spirometry_qc as qc
from dashboard import callbacks, create_app
from dashboard.components import (
    build_checklist_counter,
    build_checks_panel,
    build_error_list,
    build_grade_card,
    build_hero,
    build_metrics_row,
    build_metrics_table,
    build_sticky_status,
    build_summary,
    build_trial_options,
)
from dashboard.figures import build_figure
from dashboard.gli_panel import _report_table
from dashboard.i18n import STRINGS, recommendation_text
from dashboard.selection import err_key, filter_patient_indices, report_status

ROOT = Path(__file__).resolve().parent.parent
SAMPLE_ALL = (ROOT / "sample_data" / "all_patients.txt").read_text(encoding="utf-8")


def _iter_components(node):
    if node is None:
        return
    if isinstance(node, (list, tuple)):
        for item in node:
            yield from _iter_components(item)
        return
    if isinstance(node, Component):
        yield node
        yield from _iter_components(getattr(node, "children", None))


def _find_by_id(node, target_id):
    for comp in _iter_components(node):
        if getattr(comp, "id", None) == target_id:
            return comp
    return None


def _collect_text(node):
    if node is None:
        return ""
    if isinstance(node, str):
        return node
    if isinstance(node, (int, float)):
        return str(node)
    if isinstance(node, (list, tuple)):
        return " ".join(_collect_text(item) for item in node)
    if hasattr(node, "children"):
        return _collect_text(node.children)
    return ""


def _ctx(triggered_id, value=1):
    prop_id = f"{triggered_id}.n_clicks"
    return SimpleNamespace(
        triggered=[{"prop_id": prop_id, "value": value}],
        triggered_id=triggered_id,
    )


class DashboardTests(unittest.TestCase):
    def test_gli_fef50_fif50_delta_uses_displayed_values(self):
        phases = {
            "pre": {"report_values": {"fef50_fif50": 0.196}},
            "post": {"report_values": {"fef50_fif50": 0.204}},
        }
        panel = _report_table({"phases": phases}, {"pre": {}, "post": {}}, 5, "vi", "batch:0")
        row = next(node for node in _iter_components(panel)
                   if isinstance(node, html.Tr) and getattr(node, "key", None) == "fef50_fif50")
        values = [node.children.children for node in row.children
                  if "gli-td-val" in getattr(node, "className", "")]
        self.assertEqual(values, ["0.20", "0.20"])
        self.assertEqual(row.children[-1].children.children, "+0.00")

    def test_gli_ethnicity_is_scoped_to_batch_and_patient(self):
        raw = (ROOT / "sample_data" / "simulated_low_inspiratory_flow.txt").read_text()
        report = qc.run_all_patients(raw)[0]
        store = [{**report, "_review_batch": "batch-a"}] * 2

        def render_dropdown(batch, index, ethnicity):
            panel = callbacks.render(index, "all", None, None, 0, batch, ethnicity=ethnicity)[12]
            return next(node for node in _iter_components(panel)
                        if isinstance(node, dcc.Dropdown) and node.id["type"] == "gli-ethnicity-dd")

        first = render_dropdown(store, 0, {})
        with patch.object(callbacks, "ctx", SimpleNamespace(
            triggered_id=first.id, triggered=[{"value": 1}],
        )):
            ethnicity = callbacks.select_gli_ethnicity(1, {})
        with patch.object(callbacks, "compare_report", wraps=callbacks.compare_report) as compare:
            self.assertEqual(render_dropdown(store, 0, ethnicity).value, 1)
            self.assertEqual(compare.call_args.kwargs["ethnicity"], 1)
            self.assertEqual(render_dropdown(store, 1, ethnicity).value, 5)
            self.assertEqual(compare.call_args.kwargs["ethnicity"], 5)
            self.assertEqual(render_dropdown([{**report, "_review_batch": "batch-b"}], 0, ethnicity).value, 5)
            self.assertEqual(compare.call_args.kwargs["ethnicity"], 5)


    @classmethod
    def setUpClass(cls):
        cls.reports = qc.run_all_patients(SAMPLE_ALL)
        cls.by_id = {r["patient"]["id"]: (i, r) for i, r in enumerate(cls.reports)}

    def test_hero_summarizes_phase_statuses_in_both_languages(self):
        both_pass = self.by_id["BN001"][1]
        one_flagged = self.by_id["BN006"][1]
        single_phase = self.by_id["BN010"][1]
        both_flagged = deepcopy(one_flagged)
        both_flagged["phases"]["post"] = single_phase["phases"]["pre"]

        for lang, strings in STRINGS.items():
            for report, expected_keys, expected_phases in (
                (both_pass, ["hero_both_pass_main"], ["pre", "post"]),
                (one_flagged, ["hero_caution_main"], ["pre"]),
                (both_flagged, ["hero_caution_main", "hero_repeat_main"], ["pre", "post"]),
                (single_phase, ["hero_repeat_main"], []),
            ):
                with self.subTest(lang=lang, patient=report["patient"]["id"], headlines=expected_keys):
                    summary = build_hero(self.reports, report, "ALL", lang).children[0]
                    headline_texts = [
                        node.children for node in _iter_components(summary)
                        if getattr(node, "className", "") == "hero-line-main"
                    ]
                    self.assertEqual(headline_texts, [strings[key] for key in expected_keys])
                    summary_text = _collect_text(summary)
                    for phase in ("pre", "post"):
                        self.assertEqual(strings[f"phase_{phase}"] in summary_text, phase in expected_phases)
                    if report is both_pass:
                        self.assertEqual(summary_text.count("BN001"), 1)
                        self.assertEqual(summary_text.count("ATS/ERS 2019"), 1)
                        self.assertIn(strings["eyebrow_sessions"].format(patient_id="BN001", pre=3, post=3),
                                      summary_text)
                    for key in expected_keys:
                        if key == "hero_both_pass_main":
                            self.assertIn(strings["hero_pass_sub"], summary_text)
                        else:
                            status = key.split("_")[1]
                            self.assertIn(strings[f"hero_{status}_sub"], summary_text)
                            self.assertIn(strings[f"rec_{status}"], summary_text)

    def test_layout_has_mirabio_blocks_and_required_controls(self):
        app = create_app()
        self.assertIsNone(_find_by_id(app.layout, "patient-dd"))
        for cid in (
            "top-bar",
            "nav-tabs",
            "lang-switch",
            "lang-store",
            "lang-ack",
            "run-error-store",
            "sticky-status",
            "btn-prev-patient",
            "btn-next-patient",
            "btn-toggle-raw",
            "raw-panel",
            "run-error",
            "overview-section",
            "summary",
            "metrics-section",
            "metrics-row",
            "charts-section",
            "svc-card",
            "svc-graph",
            "svc-empty",
            "fv-card",
            "vt-card",
            "grade-card",
            "checklist-section",
            "checklist-counter",
            "error-list",
            "checks-panel",
            "trials-section",
            "metrics-table",
            "patients-section",
            "patient-list",
            "filter-bar",
            "reviewed-count",
            "trial-dd",
            "btn-reset-view",
            "gli-ref-visible",
            "gli-ref-phase",
            "gli-ethnicity",
            "gli-ref-controls",
            "mobile-nav",
        ):
            self.assertIsNotNone(_find_by_id(app.layout, cid), cid)
        self.assertTrue(_find_by_id(app.layout, "svc-card").hidden)
        lang_store = _find_by_id(app.layout, "lang-store")
        self.assertIsInstance(lang_store, dcc.Store)
        self.assertEqual(lang_store.storage_type, "local")
        self.assertEqual(lang_store.data, "vi")
        ref_store = _find_by_id(app.layout, "gli-ref-visible")
        self.assertIsInstance(ref_store, dcc.Store)
        self.assertEqual(ref_store.storage_type, "local")
        self.assertTrue(ref_store.data)

    def test_c1_empty_and_unparseable_inputs_show_error_and_keep_raw_open(self):
        res_empty = callbacks.run_qc(1, "   ")
        self.assertIsNone(res_empty[0])
        self.assertEqual(res_empty[1]["key"], "err_empty_raw")
        self.assertTrue(res_empty[2])
        self.assertIsNone(res_empty[5])
        self.assertIn("Dán dữ liệu thô", callbacks.render_run_error(res_empty[1], "vi"))
        self.assertIn("Paste raw data", callbacks.render_run_error(res_empty[1], "en"))

        res_bad = callbacks.run_qc(1, "invalid text without headers or pairs")
        self.assertIsNone(res_bad[0])
        self.assertEqual(res_bad[1]["key"], "err_no_patients")
        self.assertTrue(res_bad[2])
        self.assertIsNone(res_bad[5])
        self.assertIn("Không tìm thấy bệnh nhân", callbacks.render_run_error(res_bad[1], "vi"))
        self.assertIn("No valid patients found", callbacks.render_run_error(res_bad[1], "en"))

        with patch.object(callbacks.qc, "run_all_patients", side_effect=RuntimeError("boom")):
            res_exc = callbacks.run_qc(1, "bad raw")
        self.assertEqual(res_exc[1], {"key": "err_parse_raw", "params": {"error": "boom"}})
        self.assertIn("Không đọc được dữ liệu. boom", callbacks.render_run_error(res_exc[1], "vi"))
        self.assertIn("Could not parse input. boom", callbacks.render_run_error(res_exc[1], "en"))

        res_ok = callbacks.run_qc(1, SAMPLE_ALL)
        self.assertEqual(len(res_ok[0]), len(self.reports))
        self.assertIsNone(res_ok[1])
        self.assertEqual(callbacks.render_run_error(res_ok[1], "en"), "")
        self.assertFalse(res_ok[2])
        self.assertEqual(res_ok[3], "ALL")
        self.assertEqual(res_ok[4], [])
        self.assertEqual(res_ok[5], 0)

        self.assertTrue(callbacks.toggle_raw(1, False))
        self.assertFalse(callbacks.toggle_raw(1, True))
        self.assertEqual(callbacks.sync_raw_visibility(False)[0], "raw-panel is-collapsed")
        self.assertEqual(callbacks.sync_raw_visibility(True)[0], "raw-panel")
        self.assertEqual(callbacks.sync_raw_visibility(False, "en")[1], "Load data")
        self.assertEqual(callbacks.sync_raw_visibility(True, "en")[1], "Hide data")

    def test_c2_trial_selector_counts_real_trials_and_hides_count_when_empty(self):
        empty_opts = build_trial_options(None)
        self.assertEqual(empty_opts[0]["label"], "Tất cả lần đo")
        self.assertIsNone(re.search(r"\d", empty_opts[0]["label"]))

        empty_opts_en = build_trial_options(None, "en")
        self.assertEqual(empty_opts_en[0]["label"], "All trials")

        for pid in ("BN004", "BN010"):
            _, report = self.by_id[pid]
            opts = build_trial_options(report)
            self.assertEqual(len(report["trials"]), 3)
            self.assertEqual(opts[0]["label"], "Tất cả 3 lần đo")
            self.assertEqual(len(opts), 4)
            opts_en = build_trial_options(report, "en")
            self.assertEqual(opts_en[0]["label"], "All 3 trials")

        _, bn001 = self.by_id["BN001"]
        opts_001 = build_trial_options(bn001)
        self.assertEqual(opts_001[0]["label"], f"Tất cả {len(bn001['trials'])} lần đo")

        with patch.object(callbacks, "ctx", _ctx("selected-patient", value=self.by_id["BN004"][0])):
            out = callbacks.update_selection_state(
                self.by_id["BN004"][0], self.reports, 0, [], [], None, None
            )
        self.assertEqual(out[0][0]["label"], "Tất cả 3 lần đo")
        self.assertEqual(out[1], "all")

    def test_c3_reported_volumes_use_three_decimals(self):
        for report in self.reports:
            rv = report["report_values"]
            metrics_txt = _collect_text(build_metrics_row(report))
            if rv.get("fvc") is not None:
                self.assertIn(f"{rv['fvc']:.3f}", metrics_txt)
            if rv.get("fev1") is not None:
                self.assertIn(f"{rv['fev1']:.3f}", metrics_txt)

            table = build_metrics_table(report, [t["trial_index"] for t in report["trials"]])
            head, body = table.children
            self.assertIsInstance(head, html.Thead)
            self.assertIsInstance(head.children, html.Tr)
            self.assertIsInstance(body, html.Tbody)
            self.assertEqual(len(body.children), len(report["trials"]))
            self.assertTrue(all(isinstance(row, html.Tr) for row in body.children))
            table_txt = _collect_text(table)
            for t in report["trials"]:
                for key in ("fev1", "fvc"):
                    val = t["metrics"].get(key)
                    if isinstance(val, (int, float)):
                        self.assertIn(f"{val:.3f}", table_txt)

    def test_metrics_row_only_renders_range_bar_for_fev1_and_fvc(self):
        report = deepcopy(self.by_id["BN004"][1])
        report["patient"]["age"] = 6
        report["report_values"].update(fev1=2.000, fvc=1.800)
        report["grades"]["fev1"]["best_diff"] = 0.175
        report["grades"]["fvc"]["best_diff"] = None

        row = build_metrics_row(report, "vi")
        tiles = [c for c in _iter_components(row) if "metric-tile" in (getattr(c, "className", "") or "")]
        self.assertEqual(len(tiles), 4)
        fev1_gauges = [c for c in _iter_components(tiles[0]) if getattr(c, "className", "") == "dot-gauge"]
        fvc_gauges = [c for c in _iter_components(tiles[1]) if getattr(c, "className", "") == "dot-gauge"]
        ratio_gauges = [c for c in _iter_components(tiles[2]) if getattr(c, "className", "") == "dot-gauge"]
        pef_gauges = [c for c in _iter_components(tiles[3]) if getattr(c, "className", "") == "dot-gauge"]
        self.assertEqual(len(fev1_gauges), 1)
        self.assertEqual(len(fvc_gauges), 0)
        self.assertEqual(len(ratio_gauges), 0)
        self.assertEqual(len(pef_gauges), 0)
        self.assertIn("0.175 L", _collect_text(tiles[0]))
        self.assertIn("0.200 L", _collect_text(tiles[0]))
        self.assertIn("Cần 2 lần đạt", _collect_text(tiles[1]))
        self.assertNotIn("Lệch", _collect_text(tiles[1]))

    def test_summary_preserves_recommendation_and_counts_for_unknown_status(self):
        report = deepcopy(self.by_id["BN004"][1])
        del report["session_status"]
        del report["recommendation_key"]
        for status in ({}, {"session_status": "OTHER"}):
            with self.subTest(status=status):
                result = _collect_text(build_summary({**report, **status}))
                self.assertIn("Chưa đánh giá được phiên đo.", result)
                self.assertIn(report["recommendation"], result)
                for grade in report["grades"].values():
                    self.assertIn(f"{grade['acceptable_count']} đạt, {grade['usable_count']} dùng được", result)

    def test_unselected_curve_issues_show_severity_as_text(self):
        issue = {"label": "no plateau (EOFE not met)", "chart": "volume-time", "region": {"x_min": 0}}
        for severity, label_vi, label_en in (
            ("critical", "Nghiêm trọng", "Critical"),
            ("major", "Lỗi", "Major"),
            ("warning", "Cảnh báo", "Warning"),
        ):
            with self.subTest(severity=severity):
                report = {"trials": [{
                    "trial_index": 0, "display_name": "Pre 1",
                    "errors": [{**issue, "severity": severity}],
                }]}
                button_vi, = build_error_list(report, [0], lang="vi")
                self.assertEqual(button_vi.className, "issue-btn")
                self.assertIn(label_vi, _collect_text(button_vi))
                button_en, = build_error_list(report, [0], lang="en")
                self.assertIn(label_en, _collect_text(button_en))

    def test_chart_titles_use_axis_layout_below_ticks_in_both_languages(self):
        for lang, fv_x, vt_x in (
            ("vi", "Thể tích (L)", "Thời gian (s)"),
            ("en", "Volume (L)", "Time (s)"),
        ):
            for chart, title in (("flow-volume", fv_x), ("volume-time", vt_x)):
                figure = build_figure(None, chart, [], None, 0, lang=lang)
                self.assertEqual(figure.layout.xaxis.title.text, title)
                self.assertGreater(figure.layout.xaxis.title.standoff, 0)
                self.assertTrue(figure.layout.xaxis.automargin)
                self.assertNotIn(title, [annotation.text for annotation in figure.layout.annotations])

    def test_curve_hover_uses_coordinates_without_display_offset(self):
        trials = [
            {"trial_index": i, "display_name": f"Pre {i + 1}",
             "flow_volume": [{"volume": 1.25, "flow": 3}],
             "volume_time": [{"time": 2.25, "volume": 1.25}]}
            for i in range(2)
        ]
        for chart, raw_x, unit in (("flow-volume", 1.25, "L"), ("volume-time", 2.25, "s")):
            with self.subTest(chart=chart):
                figure = build_figure({"trials": trials}, chart, [0, 1], None, 0.5)
                trace = figure.data[1]
                self.assertEqual(trace.x[0], raw_x + 0.5)
                self.assertEqual(trace.customdata[0], raw_x)
                self.assertIn(f"%{{customdata:.3f}} {unit}", trace.hovertemplate)

    def test_i18n_keys_match_and_preserve_international_terms(self):
        self.assertEqual(set(STRINGS["vi"].keys()), set(STRINGS["en"].keys()))
        with patch.object(callbacks, "ctx", _ctx({"type": "lang-btn", "lang": "en"}, value=1)):
            self.assertEqual(callbacks.switch_language([0, 1], "vi"), "en")
        with patch.object(callbacks, "ctx", _ctx({"type": "lang-btn", "lang": "vi"}, value=1)):
            self.assertEqual(callbacks.switch_language([1, 0], "vi"), no_update)

        _, bn005 = self.by_id["BN005"]
        hero_vi = _collect_text(build_hero(self.reports, bn005, "ALL", "vi"))
        hero_en = _collect_text(build_hero(self.reports, bn005, "ALL", "en"))
        self.assertIn("ATS/ERS 2019", hero_vi)
        self.assertIn("ATS/ERS 2019", hero_en)
        self.assertNotEqual(hero_vi, hero_en)

        grade_vi = _collect_text(build_grade_card(bn005, "vi"))
        grade_en = _collect_text(build_grade_card(bn005, "en"))
        for term in ("FEV1", "FVC"):
            self.assertIn(term, grade_vi)
            self.assertIn(term, grade_en)
        self.assertIn("đạt", grade_vi)
        self.assertIn("acceptable", grade_en)

        metrics_en = _collect_text(build_metrics_row(bn005, "en"))
        for term in ("FEV1", "FVC", "FEV1/FVC", "PEF"):
            self.assertIn(term, metrics_en)

        self.assertNotEqual(recommendation_text(bn005, "vi"), recommendation_text(bn005, "en"))
        vis = [t["trial_index"] for t in bn005["trials"]]
        self.assertIn("chưa đạt", build_checklist_counter(bn005, vis, "vi"))
        self.assertIn("failed", build_checklist_counter(bn005, vis, "en"))
        self.assertIn("does not exclude FEV1", STRINGS["en"]["rsn_cough_after_first_sec"])
        self.assertIn("không loại FEV1", STRINGS["vi"]["rsn_cough_after_first_sec"])
        self.assertIn("≥", STRINGS["vi"]["rsn_fivc_exceeded"])
        self.assertIn("≥", STRINGS["en"]["rsn_fivc_exceeded"])
        checks_en = _collect_text(build_checks_panel(bn005, vis, "en"))
        self.assertIn("EOFE", checks_en)
        fig_en = build_figure(bn005, "flow-volume", vis, None, 0.8, lang="en")
        self.assertEqual(fig_en.layout.xaxis.title.text, "Volume (L)")
        self.assertEqual(fig_en.layout.annotations[0].text, "Flow (L/s)")

    def test_hero_filter_tiles_match_statuses_and_toggle(self):
        statuses = {report_status(r) for r in self.reports}
        target_status = next(s for s in ("NEED_REPEAT", "USABLE_WITH_CAUTION", "PASS") if s in statuses)
        with patch.object(callbacks, "ctx", _ctx({"type": "hero-filter-btn", "status": target_status}, value=1)):
            self.assertEqual(callbacks.update_filter([], [1], "ALL"), target_status)
        with patch.object(callbacks, "ctx", _ctx({"type": "hero-filter-btn", "status": target_status}, value=1)):
            self.assertEqual(callbacks.update_filter([], [1], target_status), "ALL")

    def test_dashboard_serves_fonts_and_scripts_locally(self):
        client = create_app().server.test_client()
        page = client.get("/").get_data(as_text=True)
        self.assertTrue(re.findall(r'<script[^>]+src="(/[^"]+)"', page))
        self.assertFalse(re.search(r'(?:src|href)="(?:https?:)?//', page))
        for font in ("Geist-Variable.woff2", "GeistMono-Variable.woff2", "OFL.txt"):
            with client.get(f"/assets/{font}") as response:
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.get_data())

    def test_c5_c6_filter_reviewed_mark_and_filtered_navigation(self):
        statuses = {report_status(r) for r in self.reports}
        target_status = next(s for s in ("NEED_REPEAT", "USABLE_WITH_CAUTION", "PASS") if s in statuses)
        filtered = filter_patient_indices(self.reports, target_status)
        self.assertTrue(filtered)

        with patch.object(callbacks, "ctx", _ctx({"type": "filter-btn", "status": target_status})):
            new_filter = callbacks.update_filter([1], "ALL")
        self.assertEqual(new_filter, target_status)

        with patch.object(callbacks, "ctx", _ctx("qc-filter", value=target_status)):
            snapped = callbacks.navigate_patient([], 0, 0, target_status, -1, self.reports)
        self.assertEqual(snapped, filtered[0])

        if len(filtered) >= 2:
            with patch.object(callbacks, "ctx", _ctx("btn-next-patient", value=1)):
                nxt = callbacks.navigate_patient([], 0, 1, target_status, filtered[0], self.reports)
            self.assertEqual(nxt, filtered[1])
            with patch.object(callbacks, "ctx", _ctx("btn-prev-patient", value=1)):
                prv = callbacks.navigate_patient([], 1, 1, target_status, nxt, self.reports)
            self.assertEqual(prv, filtered[0])

        with patch.object(callbacks, "ctx", _ctx({"type": "review-toggle", "index": filtered[0]})):
            reviewed = callbacks.toggle_reviewed([1], [], self.reports)
        self.assertEqual(reviewed, [filtered[0]])

        sidebar = callbacks.render_patient_sidebar(self.reports, target_status, reviewed, filtered[0])
        self.assertEqual(sidebar[2], f"Đã rà soát 1/{len(self.reports)}")
        self.assertTrue(sidebar[3])
        self.assertEqual(sidebar[4], len(filtered) == 1)
        self.assertEqual(self.reports[filtered[0]]["session_status"], target_status)

        sidebar_en = callbacks.render_patient_sidebar(self.reports, target_status, reviewed, filtered[0], "en")
        self.assertEqual(sidebar_en[2], f"Reviewed 1/{len(self.reports)}")

        with patch.object(callbacks, "ctx", _ctx({"type": "review-toggle", "index": filtered[0]})):
            reviewed_off = callbacks.toggle_reviewed([1], reviewed, self.reports)
        self.assertEqual(reviewed_off, [])

    def test_c8_issue_and_trial_row_selection_emphasise_dim_and_reset(self):
        target_pidx = None
        target_issue = None
        target_trial = None
        for i, r in enumerate(self.reports):
            if len(r["trials"]) < 2:
                continue
            for t in r["trials"]:
                for e in t.get("errors", []) + t.get("warnings", []):
                    if e.get("region") and e.get("chart") in ("flow-volume", "volume-time"):
                        target_pidx = i
                        target_trial = t["trial_index"]
                        target_issue = e
                        break
                if target_issue is not None:
                    break
            if target_issue is not None:
                break

        self.assertIsNotNone(target_issue)
        report = self.reports[target_pidx]
        vis = [t["trial_index"] for t in report["trials"]]
        key = err_key(target_issue["chart"], target_issue["label"], target_trial)

        with patch.object(callbacks, "ctx", _ctx({"type": "err-btn", "key": key}, value=1)):
            sel_out = callbacks.update_selection_state(
                target_pidx, self.reports, 0, [1], [], None, None
            )
        self.assertEqual(sel_out[2], key)
        self.assertEqual(sel_out[3], target_trial)
        expected_card = "vt-card" if target_issue["chart"] == "volume-time" else "fv-card"
        self.assertEqual(sel_out[4]["target"], expected_card)

        rendered = callbacks.render(target_pidx, "all", key, target_trial, 0.8, self.reports)
        fig = rendered[1] if target_issue["chart"] == "volume-time" else rendered[0]
        curve_traces = [tr for tr in fig.data if tr.mode == "lines"]
        self.assertEqual(len(curve_traces), len(vis))
        focused_name = next(t["display_name"] for t in report["trials"] if t["trial_index"] == target_trial)
        for tr in curve_traces:
            if tr.name == focused_name:
                self.assertEqual(tr.opacity, 1.0)
                self.assertGreater(tr.line.width, 2.0)
            else:
                self.assertLess(tr.opacity, 0.3)
        self.assertFalse(rendered[11])

        with patch.object(callbacks, "ctx", _ctx({"type": "trial-row", "index": target_trial}, value=1)):
            row_out = callbacks.update_selection_state(
                target_pidx, self.reports, 0, [], [1], key, target_trial
            )
        self.assertIsNone(row_out[2])
        self.assertEqual(row_out[3], target_trial)
        self.assertEqual(row_out[4]["target"], "charts-section")

        fig_row = build_figure(report, "flow-volume", vis, None, 0.8, selected_trial=target_trial)
        row_curves = [tr for tr in fig_row.data if tr.mode == "lines"]
        self.assertTrue(any(tr.name == focused_name and tr.opacity == 1.0 for tr in row_curves))
        self.assertTrue(any(tr.name != focused_name and tr.opacity < 0.3 for tr in row_curves))

        with patch.object(callbacks, "ctx", _ctx("btn-reset-view", value=1)):
            reset_out = callbacks.update_selection_state(
                target_pidx, self.reports, 1, [], [], key, target_trial
            )
        self.assertEqual(reset_out[1], "all")
        self.assertIsNone(reset_out[2])
        self.assertIsNone(reset_out[3])

        after_reset = callbacks.render(target_pidx, "all", None, None, 0.8, self.reports)
        reset_curves = [tr for tr in after_reset[0].data if tr.mode == "lines"]
        self.assertTrue(all(tr.opacity == 1.0 for tr in reset_curves))
        self.assertTrue(after_reset[11])

        with patch.object(callbacks, "ctx", _ctx({"type": "err-btn", "key": key}, value=0)):
            ignored = callbacks.update_selection_state(
                target_pidx, self.reports, 0, [0], [], None, None
            )
        self.assertIs(ignored[2], no_update)

        other_trial = next(t for t in report["trials"] if t["trial_index"] != target_trial)
        other_idx = other_trial["trial_index"]
        other_name = other_trial["display_name"]

        synced_from_err = callbacks.sync_selection_with_trial_dd(str(other_idx), key, target_trial)
        self.assertEqual(synced_from_err, (None, other_idx))

        rendered_other = callbacks.render(
            target_pidx, str(other_idx), synced_from_err[0], synced_from_err[1], 0.8, self.reports
        )
        other_curves = [tr for tr in rendered_other[0].data if tr.mode == "lines"]
        self.assertEqual(len(other_curves), 1)
        self.assertEqual(other_curves[0].name, other_name)
        self.assertEqual(other_curves[0].opacity, 1.0)
        sticky_txt = _collect_text(rendered_other[2])
        self.assertIn(other_name, sticky_txt)
        self.assertNotIn(focused_name, sticky_txt)

        synced_from_row = callbacks.sync_selection_with_trial_dd(str(other_idx), None, target_trial)
        self.assertEqual(synced_from_row, (None, other_idx))

        synced_same = callbacks.sync_selection_with_trial_dd(str(target_trial), key, target_trial)
        self.assertIs(synced_same[0], no_update)
        self.assertIs(synced_same[1], no_update)

        synced_all = callbacks.sync_selection_with_trial_dd("all", key, target_trial)
        self.assertEqual(synced_all, (None, None))

        stale_fig = build_figure(report, "flow-volume", [other_idx], key, 0.8, selected_trial=target_trial)
        stale_curves = [tr for tr in stale_fig.data if tr.mode == "lines"]
        self.assertEqual(len(stale_curves), 1)
        self.assertEqual(stale_curves[0].opacity, 1.0)
        stale_sticky = _collect_text(build_sticky_status(report, str(other_idx), key, target_trial))
        self.assertIn(other_name, stale_sticky)
        self.assertNotIn(focused_name, stale_sticky)

    def test_c9_checks_panel_collapses_passed_criteria(self):
        found_mixed = False
        for report in self.reports:
            panel = build_checks_panel(report, [t["trial_index"] for t in report["trials"]])
            details = [c for c in _iter_components(panel) if isinstance(c, html.Details)]
            for d in details:
                self.assertFalse(getattr(d, "open", False))
            if details:
                found_mixed = True
        self.assertTrue(found_mixed)


if __name__ == "__main__":
    unittest.main()
