from types import SimpleNamespace

import pytest

import sysaware.core.autotuner as autotuner


class DummyModel:
    pass


@pytest.fixture
def sample_profile() -> dict:
    return {"cpu_cores": 8, "ram_gb": 16.0, "gpu_available": True, "gpu_name": "RTX 4070", "gpu_vram_gb": 12.0}


@pytest.fixture
def candidate_maps():
    return {
        "baseline": {
            "mode": "none",
            "result": {"latency_range_ms": (10.0, 20.0), "memory_mb": 100.0, "confidence": "high", "method": "baseline"},
        },
        "int8": {
            "mode": "int8",
            "result": {"latency_range_ms": (8.0, 12.0), "memory_mb": 60.0, "confidence": "high", "method": "static+micro-benchmark"},
        },
        "fp16": {
            "mode": "fp16",
            "result": {"latency_range_ms": (5.0, 9.0), "memory_mb": 80.0, "confidence": "high", "method": "static+micro-benchmark"},
        },
    }


@pytest.mark.parametrize("goal,expected_name", [("latency", "fp16"), ("memory", "int8"), ("balanced", "int8")])
def test_autotune_selects_best_candidate_by_goal(monkeypatch: pytest.MonkeyPatch, sample_profile: dict, candidate_maps: dict, goal: str, expected_name: str) -> None:
    calls = []

    def fake_estimate_performance(model, profile):
        return model["result"]

    def fake_optimize_model(model, profile, mode="int8"):
        calls.append(mode)
        mapping = candidate_maps[mode]
        return {"mode": mode, "result": mapping["result"]}, {"method": mode, "device": "cpu", "applied": mode != "none", "skipped_reasons": []}

    def fake_baseline_estimate(model, profile):
        return candidate_maps["baseline"]["result"]

    monkeypatch.setattr(autotuner, "optimize_model", fake_optimize_model)
    monkeypatch.setattr(autotuner, "estimate_performance", fake_estimate_performance)

    # Patch baseline helper by routing through estimate_performance and keeping model as a dict.
    model = {"name": "dummy", "result": candidate_maps["baseline"]["result"]}
    monkeypatch.setattr(autotuner, "estimate_performance", lambda model, profile: model["result"])

    def fake_baseline(model_arg, profile_arg):
        return model, {"method": "baseline", "device": "original", "applied": False, "skipped_reasons": ["baseline candidate"]}, candidate_maps["baseline"]["result"]

    monkeypatch.setattr(autotuner, "_baseline_candidate", fake_baseline)

    best_config, best_model, best_result = autotuner.autotune(model, sample_profile, goal)

    assert best_config["name"] == expected_name
    assert best_config["mode"] == expected_name
    assert best_config["goal"] == goal
    assert best_config["evaluated_candidates"] == 3
    assert best_model == best_result or isinstance(best_model, dict)
    assert calls == ["int8", "fp16"]


@pytest.mark.parametrize("goal", ["latency", "memory", "balanced"])
def test_autotune_evaluates_at_most_three_candidates(monkeypatch: pytest.MonkeyPatch, sample_profile: dict, goal: str) -> None:
    seen_modes: list[str] = []

    baseline_result = {"latency_range_ms": (9.0, 10.0), "memory_mb": 90.0, "confidence": "high", "method": "baseline"}
    int8_result = {"latency_range_ms": (7.0, 8.0), "memory_mb": 50.0, "confidence": "high", "method": "int8"}
    fp16_result = {"latency_range_ms": (6.0, 7.0), "memory_mb": 70.0, "confidence": "high", "method": "fp16"}

    monkeypatch.setattr(autotuner, "_baseline_candidate", lambda model, profile: (model, {"method": "baseline"}, baseline_result))
    monkeypatch.setattr(
        autotuner,
        "optimize_model",
        lambda model, profile, mode="int8": (
            seen_modes.append(mode) or {"mode": mode},
            {"method": mode, "device": "cpu", "applied": True, "skipped_reasons": []},
        ),
    )
    monkeypatch.setattr(
        autotuner,
        "estimate_performance",
        lambda model, profile: int8_result if model.get("mode") == "int8" else fp16_result,
    )

    best_config, best_model, best_result = autotuner.autotune(DummyModel(), sample_profile, goal)
    assert best_config["evaluated_candidates"] == 3
    assert seen_modes == ["int8", "fp16"]
    assert best_result["latency_range_ms"] in {baseline_result["latency_range_ms"], int8_result["latency_range_ms"], fp16_result["latency_range_ms"]}


@pytest.mark.parametrize("goal", ["latency", "memory", "balanced"])
def test_autotune_returns_structured_best_config(monkeypatch: pytest.MonkeyPatch, sample_profile: dict, goal: str) -> None:
    baseline_result = {"latency_range_ms": (11.0, 12.0), "memory_mb": 95.0, "confidence": "high", "method": "baseline"}
    int8_result = {"latency_range_ms": (8.0, 9.0), "memory_mb": 55.0, "confidence": "high", "method": "int8"}
    fp16_result = {"latency_range_ms": (6.0, 7.0), "memory_mb": 75.0, "confidence": "high", "method": "fp16"}

    monkeypatch.setattr(autotuner, "_baseline_candidate", lambda model, profile: (model, {"method": "baseline", "device": "original"}, baseline_result))
    monkeypatch.setattr(
        autotuner,
        "optimize_model",
        lambda model, profile, mode="int8": (
            {"mode": mode},
            {"method": mode, "device": "cpu" if mode == "int8" else "cuda", "applied": True, "skipped_reasons": []},
        ),
    )
    monkeypatch.setattr(
        autotuner,
        "estimate_performance",
        lambda model, profile: int8_result if model.get("mode") == "int8" else fp16_result,
    )

    best_config, best_model, best_result = autotuner.autotune(DummyModel(), sample_profile, goal)
    assert set(best_config.keys()) == {"name", "mode", "metadata", "goal", "score", "evaluated_candidates"}
    assert isinstance(best_config["metadata"], dict)
    assert best_config["goal"] == goal
    assert isinstance(best_result, dict)


def test_autotune_rejects_none_model(sample_profile: dict) -> None:
    with pytest.raises(ValueError, match="Model cannot be None"):
        autotuner.autotune(None, sample_profile, "balanced")


def test_autotune_rejects_invalid_profile() -> None:
    with pytest.raises(ValueError, match="Profile must be a dictionary"):
        autotuner.autotune(DummyModel(), [], "balanced")


@pytest.mark.parametrize("goal", ["fast", "", None])
def test_autotune_rejects_invalid_goal(goal) -> None:
    with pytest.raises(ValueError, match="Unsupported goal"):
        autotuner.autotune(DummyModel(), {"cpu_cores": 1, "ram_gb": 1.0, "gpu_available": False, "gpu_name": "None", "gpu_vram_gb": 0.0}, goal)


def test_autotune_score_function_prefers_lower_latency_for_latency_goal() -> None:
    fast = {"latency_range_ms": (1.0, 2.0), "memory_mb": 100.0, "confidence": "high", "method": "x"}
    slow = {"latency_range_ms": (10.0, 20.0), "memory_mb": 1.0, "confidence": "high", "method": "x"}
    meta = {"accuracy_parity": {"parity_score": 1.0}}
    assert autotuner._candidate_score(fast, "latency", meta) < autotuner._candidate_score(slow, "latency", meta)


def test_autotune_score_function_prefers_lower_memory_for_memory_goal() -> None:
    low_mem = {"latency_range_ms": (10.0, 20.0), "memory_mb": 5.0, "confidence": "high", "method": "x"}
    high_mem = {"latency_range_ms": (1.0, 2.0), "memory_mb": 50.0, "confidence": "high", "method": "x"}
    meta = {"accuracy_parity": {"parity_score": 1.0}}
    assert autotuner._candidate_score(low_mem, "memory", meta) < autotuner._candidate_score(high_mem, "memory", meta)


def test_autotune_score_function_balanced_uses_weighted_combination() -> None:
    a = {"latency_range_ms": (4.0, 5.0), "memory_mb": 20.0, "confidence": "high", "method": "x"}
    b = {"latency_range_ms": (5.0, 6.0), "memory_mb": 5.0, "confidence": "high", "method": "x"}
    meta = {"accuracy_parity": {"parity_score": 1.0}}
    assert autotuner._candidate_score(a, "balanced", meta) != autotuner._candidate_score(b, "balanced", meta)


def test_autotune_with_all_blacklisted_modes() -> None:
    profile = {"gpu_available": False, "ram_gb": 8.0, "gpu_vram_gb": 0.0}
    class FakeModel:
        pass
    model = FakeModel()
    best_config, _, _ = autotuner.autotune(model, profile, "latency", blacklist=["int8", "fp16"])
    assert best_config["evaluated_candidates"] == 1
    assert best_config["name"] == "baseline"


CPU_PROFILE = {"gpu_available": False, "ram_gb": 8.0, "gpu_vram_gb": 0.0}


def _linear_model():
    torch = pytest.importorskip("torch")
    return torch.nn.Sequential(torch.nn.Linear(64, 256), torch.nn.ReLU(), torch.nn.Linear(256, 64))


def _embedding_model():
    torch = pytest.importorskip("torch")
    return torch.nn.Sequential(torch.nn.Embedding(50, 32), torch.nn.Linear(32, 50))


@pytest.mark.parametrize("build", [_linear_model, _embedding_model])
def test_half_precision_is_validated_and_benchmarked(build) -> None:
    from sysaware.core.estimator import estimate_performance
    from sysaware.core.evaluator import validator
    from sysaware.core.optimizer import _clone_model

    model = build()
    half = _clone_model(model).half()
    parity = validator.validate_parity(model, half)
    assert parity["status"] == "success"
    assert parity["parity_score"] > 0.99
    assert estimate_performance(half, CPU_PROFILE)["method"] == "static+micro-benchmark"


def test_int8_is_measured_with_its_packed_weights() -> None:
    from sysaware.core.estimator import _estimate_static_memory_mb, estimate_performance
    from sysaware.core.optimizer import apply_int8_quantization

    model = _linear_model()
    quantized, metadata = apply_int8_quantization(model)
    assert metadata["applied"], metadata["skipped_reasons"]
    ratio = _estimate_static_memory_mb(quantized) / _estimate_static_memory_mb(model)
    assert 0.2 < ratio < 0.35
    assert estimate_performance(quantized, CPU_PROFILE)["method"] == "static+micro-benchmark"


def test_nested_checkpoints_and_mixed_dtypes_are_sized() -> None:
    torch = pytest.importorskip("torch")
    from sysaware.core.estimator import _estimate_static_memory_mb

    weights = {"full": torch.zeros(1024, 256), "half": torch.zeros(1024, 512, dtype=torch.float16)}
    assert _estimate_static_memory_mb({"state_dict": weights}) == pytest.approx(2.0)


@pytest.mark.parametrize("applied, method", [(False, "static+micro-benchmark"), (True, "static")])
def test_unapplied_or_unmeasured_candidates_cannot_win(monkeypatch, sample_profile, applied, method) -> None:
    baseline = {"latency_range_ms": (1.0, 2.0), "memory_mb": 10.0, "confidence": "high", "method": "static+micro-benchmark"}
    invented = {"latency_range_ms": (0.0, 0.1), "memory_mb": 0.0, "confidence": "low", "method": method}
    monkeypatch.setattr(autotuner, "_baseline_candidate", lambda model, profile: (model, {"method": "baseline"}, baseline))
    monkeypatch.setattr(autotuner, "optimize_model", lambda model, profile, mode: (model, {"method": mode, "applied": applied}))
    monkeypatch.setattr(autotuner, "estimate_performance", lambda model, profile: invented)
    best_config, _, best_result = autotuner.autotune(DummyModel(), sample_profile, "latency")
    assert best_config["name"] == "baseline"
    assert best_result == baseline


def test_int8_is_not_applied_when_no_layer_was_quantized() -> None:
    torch = pytest.importorskip("torch")
    from sysaware.core.optimizer import apply_int8_quantization

    model = torch.nn.Sequential(torch.nn.Conv2d(3, 8, 3))
    optimized, metadata = apply_int8_quantization(model)
    assert optimized is model
    assert metadata["applied"] is False


def test_parity_is_relative_to_output_size_and_finite() -> None:
    torch = pytest.importorskip("torch")
    from sysaware.core.evaluator import validator

    def scaled(factor):
        model = torch.nn.Linear(4, 4, bias=False)
        torch.nn.init.constant_(model.weight, factor)
        return model

    # The same 10% weight error scores the same for small and large outputs.
    for size in (0.001, 1000.0):
        assert validator.validate_parity(scaled(size), scaled(size * 1.1))["parity_score"] == pytest.approx(0.99, abs=1e-4)

    overflowed = validator.validate_parity(scaled(1.0), scaled(float("inf")))
    assert overflowed["parity_score"] == 0.0
    assert "mse" not in overflowed
