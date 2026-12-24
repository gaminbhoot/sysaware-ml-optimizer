from __future__ import annotations
import math
from typing import Any, Dict
try:
    import torch
except ImportError:
    torch = None
from .estimator import _build_dummy_input
from .logging_utils import get_logger

logger = get_logger("sysaware.evaluator")

def _run(model: Any, inputs: Any) -> Any:
    if inputs.is_floating_point():
        dtype = next((p.dtype for p in model.parameters() if p.is_floating_point()), torch.float32)
        inputs = inputs.to(dtype)
    output = model(inputs)
    # Hugging Face models return a ModelOutput whose first entry is the logits or hidden state.
    if not isinstance(output, torch.Tensor):
        output = output[0]
    return output.float()

class AccuracyValidator:
    """Ensures optimization doesn't degrade model quality."""
    
    def validate_parity(self, original: Any, optimized: Any) -> Dict[str, float]:
        """
        Performs a basic parity check between original and optimized models.
        In a real scenario, this would use a small validation dataset.
        Here we use synthetic data if it's a torch module.
        """
        if torch is None or not isinstance(original, torch.nn.Module) or not isinstance(optimized, torch.nn.Module):
            return {"parity_score": 1.0, "status": "skipped (not a torch module)"}

        try:
            # Always evaluate on CPU to avoid:
            # 1. comparing tensors on different devices
            # 2. quantized::linear_dynamic not implemented on MPS
            original_cpu = original.cpu() if hasattr(original, "cpu") else original
            optimized_cpu = optimized.cpu() if hasattr(optimized, "cpu") else optimized

            first_param = next(original_cpu.parameters())
            if first_param.ndim < 2:
                return {"parity_score": 1.0, "status": "skipped (simple model)"}
            
            dummy_input = _build_dummy_input(original_cpu, 1)
            if dummy_input.is_floating_point():
                dummy_input = torch.randn_like(dummy_input)

            original_cpu.eval()
            optimized_cpu.eval()
            
            with torch.no_grad():
                out_orig = _run(original_cpu, dummy_input)
                out_opt = _run(optimized_cpu, dummy_input)

            # Error relative to the original output, so the score does not depend on the output's scale
            mse = torch.mean((out_orig - out_opt) ** 2).item()
            if not math.isfinite(mse):
                return {"parity_score": 0.0, "status": "error: output is not finite"}
            power = torch.mean(out_orig ** 2).item()
            parity_score = max(0.0, 1.0 - mse / power) if power else float(mse == 0)
            
            return {
                "parity_score": float(parity_score),
                "mse": float(mse),
                "status": "success"
            }
        except Exception as e:
            logger.warning(f"Accuracy validation failed: {e}")
            return {"parity_score": 0.0, "status": f"error: {str(e)}"}

validator = AccuracyValidator()
