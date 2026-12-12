"""Unit tests: features, evaluation protocols, conformal calibration, drift, models A-D, bundles."""
import json

import numpy as np
import pandas as pd
import pytest

from nn_pipeline import bundle
from nn_pipeline import features as F
from nn_pipeline.conformal import PageHinkley, upper_offset
from nn_pipeline.evaluation import metrics, pairwise_accuracy, splits
from nn_pipeline.models import FAMILIES, make
from runner.backends import SimBackend
from runner.plan import PlanIn, expand


@pytest.fixture(scope="module")
def sim_df():
    """A small but realistic dataset produced by the simulator backend."""
    b = SimBackend(seconds_per_run=0)
    targets = ["redis", "probe-cpu", "probe-mem", "online-boutique"]
    mixes = [["stress-cpu@1"], ["stress-cache@2"], ["stress-stream@2"], ["stress-hdd@1"], ["numpy-batch@1", "stress-cache@1"]]
    plan = PlanIn(targets=targets, neighbour_mixes=mixes, load_fracs=[0.3, 0.7], nodes=["exp-1", "exp-2"], repeats=2, solo_repeats=2)
    fps = {w: b.probe(w, "target" if w in targets else "neighbour") for w in set(targets) | {k for m in mixes for k in m}}
    solo, rows = {}, []
    for s in expand(plan):
        r = b.run(s, 60)
        if s.kind == "solo":
            solo.setdefault((s.target, s.node, s.load_frac), []).append(r["p99_ms"])
            continue
        rows.append(dict(target=s.target, node=s.node, node_type=r["node_type"], load_frac=s.load_frac,
                         slowdown=r["p99_ms"] / np.median(solo[(s.target, s.node, s.load_frac)]),
                         signals=json.dumps(r["signals"]), target_fp=json.dumps(fps[s.target][0]),
                         target_graph=json.dumps(fps[s.target][1]) if fps[s.target][1] else None,
                         nb_fps=json.dumps([fps[k][0] for k in s.neighbours])))
    return pd.DataFrame(rows)


def test_plan_expansion_puts_solos_first_and_is_deterministic():
    p = PlanIn(targets=["redis"], neighbour_mixes=[["stress-cpu@1"]], load_fracs=[0.5], nodes=["a", "b"], repeats=2, solo_repeats=3)
    s1, s2 = expand(p), expand(p)
    assert [x.key for x in s1] == [x.key for x in s2]
    assert len(s1) == 2 * (3 + 2)
    first_coloc = next(i for i, x in enumerate(s1) if x.kind == "coloc")
    assert all(x.kind == "solo" for x in s1[:first_coloc])
    assert len({x.key for x in s1}) == len(s1)


def test_plan_validation():
    with pytest.raises(ValueError):
        PlanIn(targets=["a"], neighbour_mixes=[["x"]], load_fracs=[1.5], nodes=["n"])
    with pytest.raises(ValueError):
        PlanIn(targets=["a"], neighbour_mixes=[["a", "b", "c", "d", "e"]], nodes=["n"])


def test_feature_row_sums_neighbours_and_is_complete():
    row = F.build_row({"cpu_cores": 0.5, "sens_cpu": 0.2, "solo_p99_ms": 4.0},
                      [{"cpu_cores": 1.0, "psi_mem": 0.1}, {"cpu_cores": 0.5, "psi_mem": 0.2}],
                      {"psi_cpu": 0.3}, {"cores": 2, "mem_gb": 8}, 0.6)
    assert set(row) == set(F.ALL_COLS)
    assert row["nb_cpu_cores"] == 1.5 and row["nb_count"] == 2.0
    assert row["nb_psi_mem"] == pytest.approx(0.3)
    assert row["t_solo_p99_log"] == pytest.approx(np.log(4.0))


def test_feature_row_tolerates_missing_and_nan_values():
    row = F.build_row({"cpu_cores": float("nan")}, [], {}, {}, 0.5)
    assert all(np.isfinite(v) for v in row.values())


def test_loao_never_leaks_an_application(sim_df):
    for name, tr, te in splits(sim_df, "loao"):
        assert set(sim_df.iloc[te]["target"]) == {name}
        assert name not in set(sim_df.iloc[tr]["target"])


def test_lono_holds_out_nodes(sim_df):
    folds = list(splits(sim_df, "lono"))
    assert {f[0] for f in folds} == {"exp-1", "exp-2"}


def test_conformal_offset_gives_coverage():
    rng = np.random.default_rng(0)
    y = rng.normal(size=4000)
    base = np.zeros_like(y)
    q = upper_offset(y[:2000], base[:2000], alpha=0.1)
    cov = np.mean(y[2000:] <= base[2000:] + q)
    assert 0.87 <= cov <= 0.93


def test_page_hinkley_detects_shift_but_not_noise():
    rng = np.random.default_rng(1)
    ph = PageHinkley(delta=0.01, threshold=1.0)
    assert not any(ph.update(x) for x in rng.normal(0, 0.05, 300))
    assert any(ph.update(x) for x in rng.normal(0.3, 0.05, 100))


def test_pairwise_accuracy_perfect_and_reversed():
    df = pd.DataFrame({"target": ["a"] * 4, "load_frac": [0.5] * 4})
    y = np.array([1.0, 1.2, 1.4, 1.6])
    assert pairwise_accuracy(df, y, y) == 1.0
    assert pairwise_accuracy(df, y, -y) == 0.0


@pytest.mark.parametrize("family", sorted(FAMILIES))
def test_each_model_fits_predicts_and_beats_constant(family, sim_df):
    y = sim_df["slowdown"].to_numpy()
    tr, te = np.arange(len(y)) % 4 != 0, np.arange(len(y)) % 4 == 0
    m = make(family, seed=0, **({"epochs": 60} if family == "C" else {})).fit(sim_df[tr], y[tr])
    mean, upper = m.predict(sim_df[te])
    assert mean.shape == upper.shape == (te.sum(),)
    assert np.all(upper >= mean) and np.all(mean >= 1.0)
    mae = np.mean(np.abs(mean - y[te]))
    assert mae < np.mean(np.abs(y[te] - y[tr].mean())), f"{family} no better than a constant"
    res = metrics(sim_df[te], y[te], mean, upper)
    assert res["spearman"] > 0.6
    assert res["coverage_90"] > 0.6


def test_model_a_parameters_are_non_negative(sim_df):
    m = make("A").fit(sim_df, sim_df["slowdown"].to_numpy())
    params = m.describe()["params"]
    assert len(params) == 8 and all(v >= 0 for v in params.values())


def test_bundle_round_trip_and_schema_guard(sim_df):
    m = make("B").fit(sim_df, sim_df["slowdown"].to_numpy())
    data = bundle.dump(m, {"x": 1})
    m2, meta = bundle.load(data)
    assert meta == {"x": 1}
    np.testing.assert_allclose(m.predict(sim_df.head(5))[0], m2.predict(sim_df.head(5))[0])
    import io

    import joblib
    buf = io.BytesIO()
    joblib.dump({"schema_version": 999, "feature_columns": F.ALL_COLS, "model": m, "meta": {}}, buf)
    with pytest.raises(ValueError):
        bundle.load(buf.getvalue())


def test_live_example_matches_training_features(sim_df):
    """Serving builds features from the same function as training (no skew)."""
    r = sim_df.iloc[0]
    live = F.live_example(r.target, json.loads(r.target_fp), None, json.loads(r.nb_fps), json.loads(r.signals), r.node_type, r.load_frac)
    a = F.frame(pd.DataFrame([live]))
    b = F.frame(sim_df.iloc[[0]])
    np.testing.assert_allclose(a.to_numpy(), b.to_numpy())
