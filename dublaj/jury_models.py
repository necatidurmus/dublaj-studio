"""Optional local jury workers. Each worker exits before the next model is loaded."""

import json
import os
import sys
from pathlib import Path

from . import providers
from .script import SPEAKER_MODELS

# Revisions from the archived model inventory. Installing is always an explicit action.
MODELS = {
    "emotion": (
        "emotion2vec/emotion2vec_plus_large",
        "6c303ba987b86b93193de93e34bb2b077a6bedc4",
        ["config.yaml", "configuration.json", "model.pt", "tokens.txt"],
    ),
    "adv": (
        "audeering/wav2vec2-large-robust-12-ft-emotion-msp-dim",
        "6eba34a2485ea31cb03600241787c3a5edab8626",
        ["config.json", "preprocessor_config.json", "model.safetensors"],
    ),
    "wavlm": (
        "microsoft/wavlm-base-plus-sv",
        "feb593a6c23c1cc3d9510425c29b0a14d2b07b1e",
        ["config.json", "preprocessor_config.json", "pytorch_model.bin"],
    ),
    "ecapa": (
        "speechbrain/spkrec-ecapa-voxceleb",
        "0f99f2d0ebe89ac095bcc5903c4dd8f72b367286",
        ["embedding_model.ckpt"],
    ),
    "camp": (
        "funasr/campplus",
        "e4b6ede7ce16997aff4ae69fbca1f0175e2afede",
        ["campplus_cn_common.bin"],
    ),
}
SEED = "51383efd921027683c89e5348211d93ff12ac2a8"


def root():
    return providers.models() / "jury"


def install(asr, speakers=SPEAKER_MODELS):
    import urllib.request

    import whisper
    from huggingface_hub import snapshot_download

    base = root()
    for name, (repo, rev, files) in MODELS.items():
        if name in SPEAKER_MODELS and name not in speakers:
            continue
        snapshot_download(repo, revision=rev, local_dir=base / name, allow_patterns=files)
        for f in files:
            if not (base / name / f).is_file():
                raise FileNotFoundError(f)
    if "camp" in speakers:
        package = base / "seed" / "modules" / "campplus"
        package.mkdir(parents=True, exist_ok=True)
        for directory in (package, package.parent):
            (directory / "__init__.py").touch(exist_ok=True)
        for f in ("layers.py", "DTDNN.py", "LICENSE"):
            dest = package / f
            if dest.exists():
                continue
            source = "LICENSE" if f == "LICENSE" else "modules/campplus/" + f
            url = f"https://raw.githubusercontent.com/Plachtaa/seed-vc/{SEED}/{source}"
            with urllib.request.urlopen(url, timeout=60) as r:
                data = r.read()
            dest.write_bytes(data)
    # Whisper's downloader verifies the SHA-256 in the URL without loading the model.
    if not (Path.home() / ".cache" / "whisper" / (asr + ".pt")).is_file():
        whisper._download(whisper._MODELS[asr], str(base / "whisper"), False)


def location(name):
    return Path(os.environ.get("DUBLAJ_JURY_" + name.upper(), root() / name)).expanduser().resolve()


def checkpoint(name):
    p = location("whisper") / (name + ".pt")
    if not p.is_file():
        p = Path.home() / ".cache" / "whisper" / (name + ".pt")
    return p


def required(asr, speakers=SPEAKER_MODELS):
    files = [checkpoint(asr)]
    if "camp" in speakers:
        files.extend(
            location("seed") / "modules/campplus" / name for name in ("DTDNN.py", "layers.py")
        )
    for key, (_, _, names) in MODELS.items():
        if key not in SPEAKER_MODELS or key in speakers:
            files.extend(location(key) / name for name in names)
    return files


def recording(digest, reference=False):
    from . import takes

    if reference:
        import hashlib
        import re

        if not re.fullmatch("[0-9a-f]{64}", digest):
            raise ValueError("Invalid reference")
        data = (providers.home() / "references" / (digest + ".wav")).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("Damaged reference")
        return data
    return takes.read(digest)


def raw(digest, reference=False):
    import numpy as np
    from scipy.signal import resample_poly

    from . import sound

    y = sound.decode(recording(digest, reference))
    y = resample_poly(y, 1, 3).astype(np.float32)
    return np.pad(y, (0, max(0, 1600 - len(y))))


def load(stage, asr, speakers):
    import numpy as np
    import torch

    device = "cuda" if torch.cuda.is_available() else "cpu"

    def vector(x):
        y = np.asarray(x, dtype=float).reshape(-1)
        if not np.isfinite(y).all() or np.linalg.norm(y) < 1e-9:
            raise ValueError("Invalid embedding")
        return (y / np.linalg.norm(y)).tolist()

    if stage in ("en", "tr"):
        import whisper

        model = whisper.load_model(str(checkpoint(asr)), device=device)

        def speech(y):
            r = model.transcribe(
                y,
                language=stage,
                task="transcribe",
                word_timestamps=stage == "en",
                condition_on_previous_text=False,
                fp16=device == "cuda",
                temperature=0.0,
                verbose=None,
            )
            return dict(
                text=r["text"].strip(),
                compression=max((s["compression_ratio"] for s in r["segments"]), default=0),
                words=[
                    dict(word=w["word"], start=w["start"], end=w["end"])
                    for s in r["segments"]
                    for w in s.get("words", [])
                ],
            )

        return speech
    if stage == "praat":
        import parselmouth

        def prosody(y):
            pitch = parselmouth.Sound(y, sampling_frequency=16000).to_pitch(
                time_step=0.01, pitch_floor=65, pitch_ceiling=550
            )
            hz = pitch.selected_array["frequency"]
            f = hz[hz > 0]
            median = float(np.median(f)) if len(f) else 0

            def relative(x):
                voiced = x[x > 0]
                return float(12 * np.log2(np.median(voiced) / median)) if len(voiced) else 0.0

            rms = np.array([10 * np.log10(1e-10 + np.mean(x * x)) for x in np.array_split(y, 5)])
            return dict(
                f0=median,
                pitch=[relative(x) for x in np.array_split(hz, 5)],
                energy=(rms - rms.mean()).tolist(),
            )

        return prosody
    if stage == "emotion":
        from funasr import AutoModel

        model = AutoModel(
            model=str(location(stage)), disable_update=True, device=device, trust_remote_code=False
        )

        def emotion(y):
            r = model.generate(
                input=y, granularity="utterance", extract_embedding=True, disable_pbar=True
            )[0]
            values = dict(zip(r["labels"], map(float, r["scores"]), strict=True))
            if not values or sum(values.values()) <= 0:
                raise ValueError("Missing emotion probabilities")
            return dict(
                label=max(values, key=values.get), prob=values, embedding=vector(r["feats"])
            )

        return emotion
    if stage == "adv":
        from transformers import Wav2Vec2FeatureExtractor, Wav2Vec2Model, Wav2Vec2PreTrainedModel

        class Dimensions(Wav2Vec2PreTrainedModel):
            def __init__(self, config):
                super().__init__(config)
                self.wav2vec2 = Wav2Vec2Model(config)
                self.classifier = torch.nn.ModuleDict(
                    dict(
                        dense=torch.nn.Linear(config.hidden_size, config.hidden_size),
                        out_proj=torch.nn.Linear(config.hidden_size, 3),
                    )
                )
                self.post_init()

        path = location(stage)
        fe = Wav2Vec2FeatureExtractor.from_pretrained(path, local_files_only=True)
        model, info = Dimensions.from_pretrained(
            path, local_files_only=True, output_loading_info=True
        )
        if info.get("missing_keys"):
            raise ValueError("Incomplete audEERING checkpoint")
        model.to(device).eval()

        def dimensions(y):
            inputs = fe(y, sampling_rate=16000, return_tensors="pt").input_values.to(device)
            pooled = model.wav2vec2(inputs).last_hidden_state.mean(1)
            v = model.classifier["out_proj"](torch.tanh(model.classifier["dense"](pooled)))
            return dict(
                adv=v[0].float().clamp(0, 1).cpu().tolist(), embedding=vector(pooled.cpu().numpy())
            )

        return dimensions
    if stage == "speaker":

        def restore(net, name, filename):
            net.load_state_dict(
                torch.load(location(name) / filename, map_location="cpu", weights_only=True)
            )
            return net.to(device).eval()

        if "camp" in speakers:
            import torchaudio

            sys.path.insert(0, str(location("seed")))
            from modules.campplus.DTDNN import CAMPPlus

            cam = restore(
                CAMPPlus(feat_dim=80, embedding_size=192), "camp", "campplus_cn_common.bin"
            )
        if "ecapa" in speakers:
            from speechbrain.lobes.features import Fbank
            from speechbrain.lobes.models.ECAPA_TDNN import ECAPA_TDNN
            from speechbrain.processing.features import InputNormalization

            ecapa = restore(
                ECAPA_TDNN(
                    input_size=80,
                    channels=[1024, 1024, 1024, 1024, 3072],
                    kernel_sizes=[5, 3, 3, 3, 1],
                    dilations=[1, 2, 3, 4, 1],
                    attention_channels=128,
                    lin_neurons=192,
                ),
                "ecapa",
                "embedding_model.ckpt",
            )
            fb = Fbank(n_mels=80).to(device).eval()
            norm = InputNormalization(norm_type="sentence", std_norm=False).to(device).eval()
        if "wavlm" in speakers:
            from transformers import AutoFeatureExtractor, WavLMForXVector

            wavlm, info = WavLMForXVector.from_pretrained(
                location("wavlm"), local_files_only=True, output_loading_info=True
            )
            if info["missing_keys"]:
                raise ValueError("Incomplete WavLM checkpoint")
            wavlm.to(device).eval()
            fe = AutoFeatureExtractor.from_pretrained(location("wavlm"), local_files_only=True)

        def speaker(y):
            y = np.pad(y, (0, max(0, 8800 - len(y))))
            t = torch.from_numpy(y).unsqueeze(0).to(device)
            values = {}
            if "camp" in speakers:
                m = torchaudio.compliance.kaldi.fbank(
                    t, num_mel_bins=80, dither=0.0, sample_frequency=16000
                )
                values["camp"] = vector(cam((m - m.mean(0, keepdim=True))[None]).cpu().numpy())
            if "ecapa" in speakers:
                values["ecapa"] = vector(
                    ecapa(norm(fb(t), torch.ones(1, device=device))).cpu().numpy()
                )
            if "wavlm" in speakers:
                w = wavlm(**fe(y, sampling_rate=16000, return_tensors="pt").to(device)).embeddings
                values["wavlm"] = vector(w.cpu().numpy())
            return values

        return speaker
    raise ValueError(stage)


def main():
    stage, asr, source, dest = sys.argv[1:]
    data = json.loads(Path(source).read_text(encoding="utf8"))
    with Path(dest).open("w", encoding="utf8") as writer:

        def emit(key, result):
            print(json.dumps([key, result], allow_nan=False), file=writer, flush=True)

        if stage == "moss":
            from .moss import batches

            requests = [
                (
                    (providers.home() / "takes" / (r["audio"] + ".wav"), key, r["prompt"]),
                    r["seconds"],
                )
                for key, r in data["requests"].items()
            ]
            for batch in batches(requests, data["moss"], data["cap"], data["precision"]):
                for (_, key, _), answer, size in batch:
                    emit(key, dict(answer=answer, batch=size))
            return
        import torch

        predict = load(stage, asr, data["speakers"])
        with torch.inference_mode():
            for digest in data["requests"]:
                try:
                    emit(digest, predict(raw(digest, data["requests"][digest] == "reference")))
                except (ValueError, IndexError, KeyError) as exc:
                    emit(digest, {"error": type(exc).__name__})


if __name__ == "__main__":
    main()
