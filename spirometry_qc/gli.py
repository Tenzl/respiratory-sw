from functools import lru_cache
from math import isclose, isfinite

try:
    import numpy
except ModuleNotFoundError as exc:
    if exc.name != "numpy":
        raise
    numpy = None

try:
    from pyspiro.src.spirometry.BOWERMAN_2022 import BOWERMAN_2022
    from pyspiro.src.spirometry.GLI_2012 import GLI_2012
    from pyspiro.src.volumes.GLI_2021 import GLI_2021
except ModuleNotFoundError as exc:
    if exc.name != "pyspiro":
        raise
    BOWERMAN_2022 = None
    GLI_2012 = GLI_2021 = None

INDICES = {"fev1": "FEV1", "fvc": "FVC", "fev1_fvc": "FEV1/FVC"}
SEX_CODES = {"m": 1, "male": 1, "nam": 1, "f": 0, "female": 0, "nữ": 0, "nu": 0}
PATTERNS = ("normal", "obstruction", "restriction", "prism", "mixed")


@lru_cache(maxsize=1)
def _reference():
    if BOWERMAN_2022 is None:
        raise ModuleNotFoundError("No module named 'pyspiro'", name="pyspiro")
    return BOWERMAN_2022()


def _finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value)


def demographics_issue(patient):
    age, height = patient.get("age"), patient.get("height_cm")
    if not _finite(age):
        return "age_missing"
    if not _finite(height):
        return "height_missing"
    if str(patient.get("sex")).strip().lower() not in SEX_CODES:
        return "sex_missing"
    if not 3 <= age <= 95:
        return "age_range"
    if not 50 <= height <= 250:
        return "height_range"
    return None


def classify(rows):
    if any("below" not in rows.get(key, {}) for key in INDICES):
        return None
    fev1, fvc, ratio = (rows[key]["below"] for key in INDICES)
    if ratio:
        return "mixed" if fvc else "obstruction"
    if fvc:
        return "restriction"
    return "prism" if fev1 else "normal"


def severity(row):
    if not row.get("below"):
        return None
    z = row["z"]
    if z < -4:
        return "severe"
    return "moderate" if z < -2.5 else "mild"


@lru_cache(maxsize=2)
def _extended_reference(model):
    return model()


def _compare_extended(patient, values, issue, ethnicity):
    rows = {}
    for key, model, parameter, min_age, max_age, label, options in (
        ("svc", GLI_2021, 7, 5, 80, "GLI 2021 VC (European ancestry only)", {}),
        ("fef25_75", GLI_2012, 4, 3, 90, "GLI 2012 FEF25–75", {"ethnicity": ethnicity}),
    ):
        if key not in values:
            continue
        measured = values.get(key)
        row = {"measured": measured if _finite(measured) else None, "reference": label, **options}
        rows[key] = row
        if issue:
            row["issue"] = issue
        elif not min_age <= patient["age"] <= max_age:
            row["issue"] = "age_range"
        elif not _finite(measured) or measured <= 0:
            row["issue"] = "value_missing"
        elif model is None:
            row["issue"] = "reference_missing"
        else:
            ref = _extended_reference(model)
            args = dict(sex=SEX_CODES[str(patient["sex"]).strip().lower()], age=patient["age"],
                        height=patient["height_cm"], parameter=parameter, **options)
            predicted = float(ref.predicted(**args))
            percent, z, lln, _ = map(float, ref.all(**args, value=measured))
            if all(_finite(v) for v in (predicted, percent, z, lln)):
                row.update(predicted=predicted, lln=lln, z=z, percent=percent, below=measured < lln)
            else:
                row["issue"] = "reference_missing"
    return rows


def compare_phase(patient, phase, ethnicity=5):
    if type(ethnicity) is not int or not 1 <= ethnicity <= 5:
        raise ValueError("ethnicity must be an integer from 1 to 5")
    values = phase.get("report_values", {})
    issue = demographics_issue(patient)
    rows = {}
    for parameter, key in enumerate(INDICES, 1):
        measured = values.get(key)
        valid = _finite(measured) and measured > 0
        if issue or not valid:
            rows[key] = {"issue": issue or "value_missing", "measured": measured if _finite(measured) else None}
            continue
        try:
            ref = _reference()
        except ModuleNotFoundError as exc:
            if exc.name != "pyspiro":
                raise
            rows[key] = {"issue": "reference_missing", "measured": measured}
            continue
        args = dict(sex=SEX_CODES[str(patient["sex"]).strip().lower()], age=patient["age"],
                    height=patient["height_cm"], parameter=parameter)
        predicted = float(ref.predicted(**args))
        percent, z, lln, _ = map(float, ref.all(**args, value=measured))
        rows[key] = dict(measured=measured, predicted=predicted, lln=lln, z=z, percent=percent,
                         below=measured < lln)
    rows.update(_compare_extended(patient, values, issue, ethnicity))
    grades = phase.get("grades", {})
    caution = phase.get("session_status") != "PASS" or any(
        grades.get(key, {}).get("grade") not in {"A", "B", "C"} for key in ("fev1", "fvc")
    )
    return dict(rows=rows, pattern=classify(rows), severity=severity(rows["fev1"]), caution=caution)


def compare_report(report, ethnicity=5):
    patient = report.get("patient", {})
    return {key: compare_phase(patient, phase, ethnicity) for key, phase in report.get("phases", {}).items()}


def bronchodilator_response(phases):
    response = {}
    for key in ("fev1", "fvc"):
        pre = phases.get("pre", {}).get("rows", {}).get(key, {})
        post = phases.get("post", {}).get("rows", {}).get(key, {})
        if "predicted" in pre and "predicted" in post:
            change = post["measured"] - pre["measured"]
            threshold = pre["predicted"] * 0.1
            response[key] = (100 * change / pre["predicted"], change > threshold and
                             not isclose(change, threshold, rel_tol=1e-12))
    return response
