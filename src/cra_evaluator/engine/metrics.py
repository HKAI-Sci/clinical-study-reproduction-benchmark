"""Frozen per-feature precision, recall and F1 calculation."""
from __future__ import annotations

import re
from collections import defaultdict
from typing import Any, Dict, List, Optional

CONTINUOUS_TYPES = {"mean_sd", "median_iqr"}
FIDELITY_WEIGHT = {"aligned": 1.0, "minor_drift": 0.5, "major_drift": 0.0}
PRODUCED_STATUS = set(FIDELITY_WEIGHT)
RECALL_MISS_REASONS = {"variable_missing_from_dataset", "recomputed_evidence_missing", "actual_value_missing"}
NOT_TESTABLE_REASONS = {"paper_evidence_missing", "published_value_missing"}
PRODUCED_GAP_REASONS = {
    "categorical_distribution_parse_failed",
    "count_percent_parse_failed",
    # The count WAS produced; only its `count (percent)` text form was unavailable.
    # Without this it would classify as a recall miss -- "never produced" -- which is
    # a different and wrong verdict.
    "count_percent_text_unavailable",
    "mean_sd_parse_failed",
    "median_iqr_parse_failed",
    "unsupported_summary_type",
}
SYNONYMS = {"sex": "gender", "ethnicity": "race", "ethnic": "race"}
DEMO_FIDS = {"age", "gender", "male", "female", "race"}


def _strip(key: str) -> str:
    k = str(key or "").strip().lower()
    if k.startswith("categorical_distribution:"):
        k = k.split(":", 1)[1]
    return k


def _unit(key: str) -> str:
    u = re.sub(r"[^a-z0-9]+", "", _strip(key))
    return SYNONYMS.get(u, u)


def _feature_id(published_label: str) -> str:
    """Identity of a published Table-1 row.

    Parenthetical unit/stat annotations are formatting, but level suffixes after ':'
    are row identity. Thus duplicate spec encodings of the same row collapse, while
    multi-level published rows stay separate.
    """
    s = str(published_label or "")
    s = re.sub(r"\(.*?\)", "", s)
    u = re.sub(r"[^a-z0-9]+", "", s.lower())
    return SYNONYMS.get(u, u)


METRIC_VERSION = "cra_table1"
# Payload key in cohort_score.json.
SCORE_PAYLOAD_KEY = "metrics"


def score_payload(score: Optional[dict]) -> dict:
    """The staged-metric payload from a cohort_score.json."""
    if not isinstance(score, dict):
        return {}
    for key in (SCORE_PAYLOAD_KEY,):
        value = score.get(key)
        if isinstance(value, dict):
            return value
    return {}


def stale_alignment_reason(align_rows: List[dict]) -> Optional[str]:
    """Why these alignment rows predate per-level categorical scoring, or None.

    A `categorical_distribution:` row is the definitive signature: it is one collapsed
    row standing for k published levels, which is exactly what this metric revision
    stopped emitting. Scoring such a file is not an error the scorer can see -- it
    simply reproduces the OLD number, because there are no per-level rows to find -- so
    the result would be pre-fix values stamped with a post-fix version. Refuse instead.

    Precise by construction: an artifact with no categorical sections has no aggregate
    rows and scores identically under both revisions, so it is not rejected.
    """
    aggregates = sorted(
        {
            str(row.get("variable_key") or "")
            for row in align_rows
            if str(row.get("variable_key") or "").startswith("categorical_distribution:")
        }
    )
    if not aggregates:
        return None
    shown = ", ".join(aggregates[:3]) + (" ..." if len(aggregates) > 3 else "")
    return (
        f"alignment artifact predates per-level categorical scoring "
        f"({len(aggregates)} collapsed section row(s): {shown}). "
        f"Scoring it would reproduce pre-{SCORE_PAYLOAD_KEY} numbers under a "
        f"{SCORE_PAYLOAD_KEY} label. Regenerate it with scripts/benchmark/score_submission.py "
        f"(or scripts/benchmark/rescore_campaign_scores.py, which regenerates) before scoring."
    )


def require_per_level_alignment(align_rows: List[dict], *, source: str = "") -> None:
    """Raise if `align_rows` is a stale artifact. See `stale_alignment_reason`."""
    reason = stale_alignment_reason(align_rows)
    if reason:
        raise ValueError(f"{source + ': ' if source else ''}{reason}")


# Symbols that carry meaning in a level label. `_unit`/`_feature_id` strip every
# non-alphanumeric character, so '< 60' and '>= 60' would otherwise both become '60'.
_LEVEL_SYMBOLS = ((">=", "ge"), ("<=", "le"), ("≥", "ge"), ("≤", "le"), (">", "gt"), ("<", "lt"))


def section_child_unit(section_label: str, child_label: str, index: int) -> str:
    """Canonical counted-unit token for ONE level of a categorical section.

    The single identity for section children, shared by alignment-row indexing and by
    the published denominator. Two properties the old `_feature_id` path lacked:
    comparator symbols survive ('< 60' and '>= 60' stay distinct), and `index` keeps
    repeated labels apart -- a section may legitimately publish 'No'/'Yes' a dozen
    times (gv-sards), and those are distinct published rows, not one.
    """
    label = str(child_label or "")
    for symbol, word in _LEVEL_SYMBOLS:
        label = label.replace(symbol, f" {word} ")
    return _unit(f"{_feature_id(section_label)}|{int(index)}|{label}")


def _feature_id_with_section(published_label: str, section_label: str = "") -> str:
    fid = _feature_id(published_label)
    section_fid = _feature_id(section_label)
    if not fid or not section_fid:
        return fid
    return f"{section_fid}:{fid}"


def _feature_base_id(published_label: str) -> str:
    s = str(published_label or "").split(":", 1)[0]
    s = re.sub(r"\(.*?\)", "", s)
    u = re.sub(r"[^a-z0-9]+", "", s.lower())
    return SYNONYMS.get(u, u)


def spec_members(spec: Optional[dict]) -> Dict[str, set]:
    """published feature_id -> set of spec member units (for alignment lookup)."""
    spec = spec or {}
    m: Dict[str, set] = defaultdict(set)
    for v in spec.get("variables", []) or []:
        pl = str(v.get("published_label") or "").strip()
        if pl:
            fid = _feature_id(pl)
            m[fid].add(_unit(v.get("variable_key")))
            base_fid = _feature_id(pl.split("|", 1)[0]) if "|" in pl else ""
            if base_fid and base_fid != fid:
                m[fid].add(base_fid)
    for v in (spec.get("cohort_profile") or {}).get("profile_variables", []) or []:
        parent = _unit(v.get("source_column") or "")
        if parent and str(v.get("published_label") or "").strip():
            m[parent].add(_unit(v.get("variable_key")))
    return m


def _spec_stype(spec: Optional[dict]) -> Dict[str, str]:
    st: Dict[str, str] = {}
    for v in (spec or {}).get("variables", []) or []:
        pl = str(v.get("published_label") or "").strip()
        if pl:
            st.setdefault(_feature_id(pl), str(v.get("summary_type") or ""))
    return st


def _build_features(spec: Optional[dict]):
    """Fallback (spec-relative) denominator: testable Table-1 rows grouped by
    published_label, split into demographic units and feature units.
    Returns (demo_fids:set, feat_fids:{fid:stype})."""
    spec = spec or {}
    demo, feats = set(), {}
    for v in spec.get("variables", []) or []:
        pl = str(v.get("published_label") or "").strip()
        if not pl:
            continue
        fid = _feature_id(pl)
        if not fid:
            continue
        if fid in DEMO_FIDS or _unit(v.get("variable_key")) in DEMO_FIDS:
            demo.add(fid)
        else:
            feats.setdefault(fid, str(v.get("summary_type") or ""))
    for v in (spec.get("cohort_profile") or {}).get("profile_variables", []) or []:
        if str(v.get("published_label") or "").strip():
            parent = _unit(v.get("source_column") or "")
            if parent:
                demo.add(parent)
    return demo, feats


def _index_alignment(align_rows: List[dict]):
    """unit -> rows.

    A row carrying `section_label` is one LEVEL of a categorical section: it is indexed
    under its exact `section_child_unit` only, with no bare-label or section aliases, so
    a level can never be answered by a sibling level or by its section. Rows without
    `section_label` keep the historical behaviour, including the trailing-'n' alias that
    lets `racen` match the spec unit `race`.
    """
    idx: Dict[str, list] = defaultdict(list)
    participants = None
    for r in align_rows:
        vk = str(r.get("variable_key") or "").strip()
        if vk == "participants":
            if participants is None or str(r.get("cell") or "").strip().lower() == "total":
                participants = r
            continue
        section_label = str(r.get("section_label") or "").strip()
        if section_label:
            unit = section_child_unit(
                section_label, r.get("paper_label"), r.get("section_index") or 0
            )
            if unit:
                idx[unit].append(r)
            continue
        u = _unit(vk)
        if not u:
            continue
        idx[u].append(r)
        if u.endswith("n") and len(u) > 2:
            idx[u[:-1]].append(r)  # 'racen' -> also 'race'
    return idx, participants


def _rows_for(units, idx) -> List[dict]:
    seen, out = set(), []
    for u in units:
        for r in idx.get(u, []):
            rid = id(r)
            if rid not in seen:
                seen.add(rid)
                out.append(r)
    return out


def _published_units(published: Optional[dict], fid: str) -> set:
    if not isinstance(published, dict):
        return set()
    members = published.get("members")
    if not isinstance(members, dict):
        return set()
    raw = members.get(fid, set())
    if isinstance(raw, (list, tuple, set)):
        return {str(item) for item in raw if str(item)}
    return set()


def _outcome(rows: List[dict]):
    if not rows:
        return "recall_miss", []
    produced = [r for r in rows if r.get("alignment_status") in PRODUCED_STATUS]
    recall_miss = [
        r
        for r in rows
        if str(r.get("failure_reason") or "").strip() in RECALL_MISS_REASONS
    ]
    if produced:
        return "produced", produced + recall_miss
    reasons = {str(r.get("failure_reason") or "").strip() for r in rows}
    if reasons & PRODUCED_GAP_REASONS:
        return "produced", rows
    if reasons & RECALL_MISS_REASONS:
        return "recall_miss", []
    if reasons and reasons <= NOT_TESTABLE_REASONS:
        return "not_testable", []
    return "recall_miss", []


def _fid_cells_weight(cells):
    return sum(FIDELITY_WEIGHT.get(c.get("alignment_status"), 0.0) for c in cells), len(cells)


def score_alignment_rows(align_rows: List[dict], spec: Optional[dict],
                         structure: Optional[dict] = None,
                         published: Optional[dict] = None) -> Dict[str, Any]:
    """published (optional): {'feats': {fid: summary_type}, 'demo': set(fid)} enumerated
    from the TRUE published Table 1. When given, it is the denominator (absolute coverage
    vs the paper; rows the spec missed count as recall misses for everyone). When omitted,
    falls back to the spec-relative denominator."""
    members = spec_members(spec)
    stype_map = _spec_stype(spec)
    if published is not None:
        demo_fids = set(published.get("demo") or set())
        feat_fids = dict(published.get("feats") or {})
    else:
        demo_fids, feat_fids = _build_features(spec)
    idx, participants = _index_alignment(align_rows)

    def _classify(fid):
        units = members.get(fid, set()) | _published_units(published, fid) | {fid}
        return _outcome(_rows_for(units, idx))

    # ---------- Stage 1: cohort size ----------
    size = None
    if participants:
        try:
            a = float(str(participants.get("actual_value") or participants.get("recomputed") or "").replace(",", ""))
            p = float(str(participants.get("published_value") or participants.get("published") or "").replace(",", ""))
            if p:
                size = {"n_agent": int(a), "n_paper": int(p), "rel_err": abs(a - p) / p,
                        "score": max(0.0, 1.0 - abs(a - p) / p)}
        except (ValueError, TypeError):
            size = None

    # ---------- Stage 1: demographics ----------
    d_prod = d_miss = d_fsum = d_fn = 0
    demo_detail = {}
    for fid in sorted(demo_fids):
        outcome, cells = _classify(fid)
        if outcome == "not_testable":
            continue
        if outcome == "produced":
            d_prod += 1
            w, n = _fid_cells_weight(cells)
            d_fsum += w
            d_fn += n
            demo_detail[fid] = max((c.get("alignment_status") for c in cells),
                                   key=lambda s: FIDELITY_WEIGHT.get(s, -1), default="")
        else:
            d_miss += 1
            demo_detail[fid] = "recall_miss"
    demo_denom = d_prod + d_miss
    stage1 = {
        "cohort_size": size,
        "demographic": {"coverage": (d_prod / demo_denom) if demo_denom else None,
                        "fidelity": (d_fsum / d_fn) if d_fn else None,
                        "n_expected": demo_denom, "n_produced": d_prod, "detail": demo_detail},
    }

    # ---------- Stage 2: features (grouped by published Table-1 row) ----------
    f_prod = f_miss = 0
    f_fsum = f_fn = 0
    by_type = {"categorical": {"p": 0, "m": 0, "fs": 0.0, "fn": 0},
               "continuous": {"p": 0, "m": 0, "fs": 0.0, "fn": 0}}
    miss_list = []
    for fid, stype in sorted(feat_fids.items()):
        outcome, cells = _classify(fid)
        if outcome == "not_testable":
            continue
        stype = stype or stype_map.get(fid, "")
        grp = "continuous" if stype in CONTINUOUS_TYPES else "categorical"
        if outcome == "produced":
            f_prod += 1
            by_type[grp]["p"] += 1
            w, n = _fid_cells_weight(cells)
            f_fsum += w
            f_fn += n
            by_type[grp]["fs"] += w
            by_type[grp]["fn"] += n
        else:
            f_miss += 1
            by_type[grp]["m"] += 1
            miss_list.append(fid)
    f_denom = f_prod + f_miss
    cov = (f_prod / f_denom) if f_denom else None
    fid_ = (f_fsum / f_fn) if f_fn else None

    def _grp(g):
        d = by_type[g]
        den = d["p"] + d["m"]
        return {"coverage": (d["p"] / den) if den else None,
                "fidelity": (d["fs"] / d["fn"]) if d["fn"] else None,
                "n_expected": den, "n_produced": d["p"]}

    alignment = None
    if cov is not None:
        alignment = 0.0 if f_prod == 0 else (cov * fid_ if fid_ is not None else None)

    stage2 = {
        "coverage": cov, "fidelity": fid_,
        "alignment": alignment,
        "n_expected": f_denom, "n_produced": f_prod, "n_recall_miss": f_miss,
        "recall_miss": miss_list,
        "categorical": _grp("categorical"), "continuous": _grp("continuous"),
    }

    # ---------- Stage 3: assembly / auditability ----------
    stage3 = None
    if structure is not None:
        checks = {"structure_ok": not structure.get("errors"), "nonempty": bool(structure.get("nrows")),
                  "keys_present": bool(structure.get("keys_present")), "no_dup_keys": not structure.get("dup_keys")}
        stage3 = {"auditability": sum(checks.values()) / len(checks), "checks": checks}

    return {"metric_version": "v4_stage", "stage1_cohort": stage1,
            "stage2_features": stage2, "stage3_assembly": stage3}


def spec_completeness(spec: Optional[dict], published: Optional[dict]) -> Dict[str, Any]:
    """How much of the true published denominator the spec exposes to scoring.

    This is owned by TaskAnalyst / benchmark case authoring, not by the downstream
    build agent. It is intentionally separate from build alignment.
    """
    spec_demo, spec_feats = _build_features(spec)
    pub_demo = set((published or {}).get("demo") or set())
    pub_feats = dict((published or {}).get("feats") or {})
    spec_feat_ids = set(spec_feats)
    pub_feat_ids = set(pub_feats)

    def ratio(num: int, den: int):
        return (num / den) if den else None

    def typed(stypes, wanted):
        if wanted == "continuous":
            return {fid for fid, stype in stypes.items() if stype in CONTINUOUS_TYPES}
        return {fid for fid, stype in stypes.items() if stype not in CONTINUOUS_TYPES}

    pub_cont = typed(pub_feats, "continuous")
    pub_cat = typed(pub_feats, "categorical")
    spec_cont = typed(spec_feats, "continuous")
    spec_cat = typed(spec_feats, "categorical")

    feature_hit = spec_feat_ids & pub_feat_ids
    demo_hit = spec_demo & pub_demo
    return {
        "stage1": {
            "n_spec_demo": len(spec_demo),
            "n_published_demo": len(pub_demo),
            "n_spec_in_published_demo": len(demo_hit),
            "demo_completeness": ratio(len(demo_hit), len(pub_demo)),
        },
        "stage2": {
            "n_spec_features": len(spec_feat_ids),
            "n_published_features": len(pub_feat_ids),
            "n_spec_in_published_features": len(feature_hit),
            "feature_completeness": ratio(len(feature_hit), len(pub_feat_ids)),
            "n_spec_categorical": len(spec_cat),
            "n_published_categorical": len(pub_cat),
            "categorical_completeness": ratio(len(spec_cat & pub_cat), len(pub_cat)),
            "n_spec_continuous": len(spec_cont),
            "n_published_continuous": len(pub_cont),
            "continuous_completeness": ratio(len(spec_cont & pub_cont), len(pub_cont)),
            "missing_published_features": sorted(pub_feat_ids - spec_feat_ids),
        },
    }


def score_decomposed_rows(align_rows: List[dict], spec: Optional[dict],
                          *, published: Optional[dict],
                          structure: Optional[dict] = None) -> Dict[str, Any]:
    """Return the decomposed benchmark view.

    `conditional` is the fair agent-comparison surface (spec-relative). `absolute` is
    the end-to-end diagnostic against true published rows. `spec_completeness` reports
    how complete the evaluation spec is and must not be charged to GPT/DataBuilder.
    """
    return {
        "metric_version": "v4_decomposed",
        "conditional": score_alignment_rows(align_rows, spec, structure=structure),
        "absolute": score_alignment_rows(
            align_rows, spec, structure=structure, published=published
        ),
        "spec_completeness": spec_completeness(spec, published),
    }


# ===================================================================================
# Staged metric: Stage-1 success (cohort size + age + sex) + Stage-2 precision/recall vs
# the true published Table 1. Redesign 2026-07-03:
#   Stage 1  - a run SUCCEEDS only if BOTH hold: (a) cohort_size_consistency within
#              tolerance (size score >= floor) AND (b) age & sex matched within
#              statistical tolerance (alignment_status == aligned; minor_drift no longer counts).
#              The per-run stage-1 result is pass/fail; the reported stage-1 metric is
#              the success RATE over runs.
#   Stage 2  - precision & recall over the FULL published Table-1 feature count.
#              correct := alignment_status == aligned (matched within TIGHT tolerance);
#                         minor_drift and major_drift both = produced-but-wrong
#              recall    = n_correct / |P_features|     (coverage of the true table)
#              precision = n_correct / n_produced       (fidelity of what was produced)
#              FAILED stage-1 runs are NOT dropped: their feature extraction is counted
#              as all-zero (P=R=F1=0) and averaged in with the successful runs, so a
#              failed cohort drags the stage-2 mean down instead of vanishing.
#              (The per-run scorer below still computes raw stage-2 P/R for every run;
#              the zero-on-failure aggregation lives in rescore_staged.py.)
# ===================================================================================

# 2026-07-03: tightened to ONLY "aligned". minor_drift (matched but outside the
# tight tolerance, fidelity 0.5) is NO LONGER counted as correct -- it now lowers
# precision like a wrong value. Applies to BOTH the Stage-1 age/sex gate and the
# Stage-2 correct test (single source of truth).
CORRECT_STATUS = {"aligned"}
_AGE_RE = re.compile(r"(^|[^a-z])age([^a-z]|$)")
_SEX_RE = re.compile(r"(^|[^a-z])(sex|gender|male|female)([^a-z]|$)")


def _gate_status(align_rows: List[dict], rx) -> str:
    """WORST alignment status of any row whose key/label matches a demographic concept.

    Scans the raw alignment rows directly (not the spec/published index) so it is immune
    to the synonym/alias mismatches between published labels (`Sex`) and validator keys
    (`categorical_distribution:sexn`, `male`). Returns 'missing' if nothing produced.

    Worst, not best: once a categorical demographic is decomposed into per-level rows,
    `Male` and `Female` are separate rows, and taking the best would let one aligned
    level mask a drifted sibling -- silently converting a Stage-1 failure into a pass,
    which zeroes nothing and inflates Stage 2. `section_label` joins the match text so a
    level whose own label carries no demographic token ('White' under 'Race, n (%)')
    still binds to the right gate.
    """
    produced = []
    for r in align_rows:
        text = " ".join(
            [
                _strip(r.get("variable_key")),
                str(r.get("paper_label") or ""),
                str(r.get("section_label") or ""),
            ]
        ).lower()
        if rx.search(text):
            st = str(r.get("alignment_status") or "")
            if st in PRODUCED_STATUS:
                produced.append(st)
    if not produced:
        return "missing"
    return min(produced, key=lambda s: FIDELITY_WEIGHT.get(s, -1))


def _is_demo_fid(fid: str) -> bool:
    """True if a published-row id is demographic (age/sex/race), robust to the
    label-format quirks that make parse_published mis-route e.g. 'Gender, n (%)'->'gendern'
    or 'Race, White'->'racewhite'. Demographics belong to the Stage-1 gate, never to the
    Stage-2 feature denominator."""
    raw = str(fid or "")
    candidates = {raw, *re.split(r"[:|]", raw)}
    for candidate in candidates:
        value = SYNONYMS.get(candidate, candidate)
        if value in DEMO_FIDS:
            return True
        if value.endswith("n") and SYNONYMS.get(value[:-1], value[:-1]) in DEMO_FIDS:
            return True
        if any(value.startswith(d) for d in DEMO_FIDS):
            return True
    return False


def _best_status(cells: List[dict]) -> str:
    return max((c.get("alignment_status") for c in cells),
              key=lambda s: FIDELITY_WEIGHT.get(s, -1), default="")


def _all_cells_correct(cells: List[dict]) -> bool:
    return bool(cells) and all(
        str(cell.get("alignment_status") or "") in CORRECT_STATUS for cell in cells
    )


def _pr(pub: int, prod: int, correct: int, wrong: int) -> Dict[str, Any]:
    precision = (correct / prod) if prod else None
    recall = (correct / pub) if pub else None
    if prod == 0 and pub:
        # Produced nothing against a non-empty published Table 1: a total miss.
        # precision stays None (0/0 undefined) but F1 must be 0, not None, so a run
        # that extracted zero features is scored as a real failure (0) instead of
        # silently vanishing from means as an undefined value.
        f1 = 0.0
    elif precision is not None and recall is not None:
        f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
    else:
        f1 = None
    return {"precision": precision, "recall": recall, "f1": f1,
            "n_published": pub, "n_produced": prod, "n_correct": correct, "n_wrong": wrong}


def score_staged(align_rows: List[dict], spec: Optional[dict],
                 *, published: Optional[dict],
                 structure: Optional[dict] = None) -> Dict[str, Any]:
    """Stage-1 gate + Stage-2 precision/recall against the true published Table 1.

    `published` supplies the denominator {'feats': {fid: summary_type}, 'demo': set}.
    The Stage-2 feature denominator is the published feature rows minus anything that
    looks demographic (those are Stage-1 only). When `published` is omitted, falls back
    to the spec-relative feature set (still demographic-filtered).
    """
    members = spec_members(spec)
    stype_map = _spec_stype(spec)
    base = score_alignment_rows(align_rows, spec, structure=structure, published=published)
    size = base["stage1_cohort"]["cohort_size"]

    if published is not None:
        feat_fids = dict(published.get("feats") or {})
    else:
        _, feat_fids = _build_features(spec)
    feat_fids = {fid: st for fid, st in feat_fids.items() if fid and not _is_demo_fid(fid)}

    idx, _participants = _index_alignment(align_rows)

    def classify(fid):
        exact = _published_units(published, fid)
        units = set(members.get(fid, set())) | exact | {fid}
        # The section base is a LAST-RESORT alias. When the denominator already carries
        # an exact per-level unit for this fid, adding the section would let a child
        # consume a stale aggregate row alongside its own -- and `_all_cells_correct` is
        # a conjunction, so the aggregate's status would win.
        if not any(unit in idx for unit in exact):
            base_fid = _feature_base_id(fid)
            if base_fid and base_fid != fid:
                units.add(base_fid)
        return _outcome(_rows_for(units, idx))

    # ---------- Stage 1: gate on age + sex ----------
    # Detect age/sex directly from the alignment rows (robust to label-vs-key naming).
    age_st = _gate_status(align_rows, _AGE_RE)
    sex_st = _gate_status(align_rows, _SEX_RE)
    age_present = age_st in PRODUCED_STATUS
    sex_present = sex_st in PRODUCED_STATUS
    age_aligned = age_st in CORRECT_STATUS
    sex_aligned = sex_st in CORRECT_STATUS
    gate_present = age_present and sex_present          # age & sex could be matched at all
    gate_aligned = age_aligned and sex_aligned         # age & sex matched AND within tolerance

    stage1 = {
        "gate_present": gate_present,
        "gate_aligned": gate_aligned,
        "age_status": age_st,
        "sex_status": sex_st,
        "cohort_size": size,
    }

    # ---------- Stage 2: precision / recall over true published features ----------
    cat = {"pub": 0, "prod": 0, "correct": 0, "wrong": 0}
    con = {"pub": 0, "prod": 0, "correct": 0, "wrong": 0}
    missing = []
    for fid, stype in sorted(feat_fids.items()):
        outcome, cells = classify(fid)
        if outcome == "not_testable":
            continue                          # no ground truth -> out of both denominators
        stype = stype or stype_map.get(fid, "")
        grp = con if stype in CONTINUOUS_TYPES else cat
        grp["pub"] += 1
        if outcome == "produced":
            grp["prod"] += 1
            if _all_cells_correct(cells):
                grp["correct"] += 1
            else:
                grp["wrong"] += 1
        else:                                 # recall_miss: agent never produced it
            missing.append(fid)

    tot = {k: cat[k] + con[k] for k in cat}
    stage2 = {**_pr(tot["pub"], tot["prod"], tot["correct"], tot["wrong"]),
              "n_missing": tot["pub"] - tot["prod"],
              "missing": missing,
              "categorical": _pr(cat["pub"], cat["prod"], cat["correct"], cat["wrong"]),
              "continuous": _pr(con["pub"], con["prod"], con["correct"], con["wrong"])}

    return {
        "metric_version": METRIC_VERSION,
        "stage1": stage1,
        "stage2": stage2,
        "stage3": base.get("stage3_assembly"),
    }
