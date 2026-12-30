"""CLI: python -m spirometry_qc [file]  — đọc raw từ file hoặc stdin, in tóm tắt QC."""

import sys

from .pipeline import run_all_patients


def _status_letter(measure: dict) -> str:
    if measure["acceptable"]:
        return "A"
    return "U" if measure["usable"] else "-"


def main() -> int:
    if len(sys.argv) > 1:
        with open(sys.argv[1], "r", encoding="utf-8") as f:
            raw_data = f.read()
    else:
        raw_data = sys.stdin.read()

    reports = run_all_patients(raw_data)
    if not reports:
        print("Không parse được dữ liệu. Kiểm tra header bệnh nhân và các group x@y.",
              file=sys.stderr)
        return 1

    for i, r in enumerate(reports, 1):
        p = r["patient"]
        print(f"\n=== Bệnh nhân {i}: {p.get('id')} | tuổi {p.get('age')} | "
              f"{p.get('sex')} | {len(r['trials'])} lần đo ===")
        phases = r.get("phases") or {None: r}
        for phase, result in phases.items():
            if phase:
                print(f"  {'Trước thuốc' if phase == 'pre' else 'Sau thuốc'}")
            print(f"  Trạng thái: {result['session_status']}")
            for key, name in (("fev1", "FEV1"), ("fvc", "FVC ")):
                g = result["grades"][key]
                print(f"  {name} grade: {g['grade']} "
                      f"(acceptable={g['acceptable_count']}, "
                      f"usable={g['usable_count']}, "
                      f"diff={g['best_diff']})")
            rv = result["report_values"]
            print(f"  Báo cáo: FEV1={rv['fev1']} L, FVC={rv['fvc']} L, "
                  f"FEV1/FVC={rv.get('fev1_fvc')}, PEF={rv.get('pef')} L/s")
            print(f"  Khuyến nghị: {result['recommendation']}")
        for t in r["trials"]:
            errs = "; ".join(e["label"] for e in t["errors"]) or "không lỗi nặng"
            print(f"    - Trial {t['trial_index'] + 1}: "
                  f"FEV1[{_status_letter(t['fev1'])}] "
                  f"FVC[{_status_letter(t['fvc'])}] | {errs}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
