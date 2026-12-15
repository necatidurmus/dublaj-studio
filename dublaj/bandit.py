"""Standalone worker in an operator-supplied local Bandit v2 environment."""

import sys
from pathlib import Path

import numpy as np


def separate(model, audio, device):
    import torch

    chunk = 384000
    step = chunk // 4
    n = len(audio)
    fade = np.linspace(0.001, 1, 24000, dtype="f")
    window = np.ones(chunk, "f")
    window[: len(fade)] = fade
    window[-len(fade) :] = fade[::-1]
    accum = np.zeros((3, n), "f")
    norm = np.zeros(n, "f")
    with torch.inference_mode():
        for start in range(0, n, step):
            end = min(start + chunk, n)
            count = end - start
            x = np.zeros(chunk, "f")
            x[:count] = audio[start:end]
            answer = model(torch.from_numpy(x)[None, None].to(device))
            if isinstance(answer, dict):
                answer = answer.get("estimates", answer)
            if isinstance(answer, dict):
                values = {key.lower(): v for key, v in answer.items()}
                stems = [values[k] for k in ("speech", "music", "sfx")]
            else:
                stems = [answer[:, i] for i in range(3)]
            for i, stem in enumerate(stems):
                if isinstance(stem, dict):
                    stem = stem["audio"]
                y = stem.squeeze().float().cpu().numpy()
                if y.ndim != 1 or len(y) < count or not np.isfinite(y).all():
                    raise ValueError("Invalid Bandit output")
                accum[i, start:end] += y[:count] * window[:count]
            norm[start:end] += window[:count]
            if end == n:
                break
    accum /= norm
    return accum


def main():
    import torch

    root, folder = map(Path, sys.argv[1:])
    sys.path.insert(0, str(root / "msst"))
    from utils.settings import get_model_from_config

    model, _ = get_model_from_config(
        "bandit_v2", str(root / "weights/config_dnr_bandit_v2_mus64.yaml")
    )
    state = torch.load(
        root / "weights/checkpoint-multi_fixed.ckpt", map_location="cpu", weights_only=True
    )
    model.load_state_dict(state.get("state_dict", state), strict=True)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model.to(device).eval()
    data = np.load(folder / "input.npy", mmap_mode="r", allow_pickle=False)
    for i in range(data.shape[1]):
        print(f"Bandit {i + 1}/{data.shape[1]}", flush=True)
        pieces = separate(model, data[:, i], device)
        for label, values in zip(("speech", "music", "effects"), pieces, strict=True):
            np.save(folder / f"{label}-{i}.npy", values, allow_pickle=False)
        del pieces


if __name__ == "__main__":
    main()
