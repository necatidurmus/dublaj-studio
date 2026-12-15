"""Batched performance notes for WAV takes. Model imports are optional."""

import gc
import hashlib
import json
import re
import wave

from . import providers

steps = (1, 2, 4, 8, 16)


def budget(free_gib, seconds, cap):
    # Reserve 1.5 GiB for allocator spikes. Free memory is read AFTER model load.
    cost = 0.65 + max(1, seconds) * 0.045
    return max([1] + [n for n in steps if n <= cap and n * cost <= free_gib - 1.5])


def schedule(items, infer, free, release, oom, cap=16):
    pending = sorted(items, key=lambda item: item[1])
    while pending:
        limit = min(len(pending), cap)
        n = budget(free(), pending[limit - 1][1], limit)
        batch = pending[:n]
        try:
            result = infer([x[0] for x in batch])
        except oom:
            if n == 1:
                raise
            cap = n // 2
        else:
            if len(result) != n:
                raise RuntimeError("MOSS batch size mismatch")
            yield [(item[0], note, n) for item, note in zip(batch, result)]
            del pending[:n]
            continue
        gc.collect()
        release()


def collate(rows, torch, pad_id, audio_id):
    pad = torch.nn.functional.pad
    width = max(x["input_ids"].shape[1] for x in rows)
    frames = max(x["audio_data"].shape[-1] for x in rows)

    def left(k, value):
        return torch.cat([pad(r[k], (width - r[k].shape[1], 0), value=value) for r in rows])

    ids = left("input_ids", pad_id)
    return dict(
        input_ids=ids,
        attention_mask=left("attention_mask", 0),
        audio_input_mask=ids == audio_id,
        audio_data=torch.cat(
            [pad(r["audio_data"], (0, frames - r["audio_data"].shape[-1])) for r in rows]
        ),
        audio_data_seqlens=torch.cat([r["audio_data_seqlens"] for r in rows]),
    )


def precision(name, free, mode):
    """Estimate model load headroom separately from batch activation memory."""
    if mode != "auto":
        return mode
    return "nf4" if free < (20 if name == "moss8" else 12) else "native"


def batches(files, model_name, cap, mode):
    import numpy as np
    import torch
    from src.modeling_moss_audio import MossAudioModel
    from src.processing_moss_audio import MossAudioProcessor

    from . import sound

    path = providers.models() / model_name
    if not path.is_dir():
        raise FileNotFoundError(path)
    device = "cuda:0" if torch.cuda.is_available() else "cpu"
    options = {}
    if device == "cpu" and mode == "nf4":
        raise ValueError("NF4 requires CUDA")
    if device != "cpu":
        available = torch.cuda.mem_get_info()[0] / 2**30
        selected = precision(model_name, available, mode)
        print(torch.cuda.get_device_name(), round(available, 2), "GiB free", selected, flush=True)
        if selected == "nf4":
            from transformers import BitsAndBytesConfig

            options["quantization_config"] = BitsAndBytesConfig(
                load_in_4bit=True,
                bnb_4bit_quant_type="nf4",
                bnb_4bit_compute_dtype=torch.bfloat16
                if torch.cuda.is_bf16_supported()
                else torch.float16,
            )
    model = MossAudioModel.from_pretrained(
        str(path), local_files_only=True, dtype="auto", device_map=device, **options
    ).eval()
    proc = MossAudioProcessor.from_pretrained(
        str(path), local_files_only=True, enable_time_marker=True
    )
    pad_id = proc.tokenizer.pad_token_id or proc.tokenizer.eos_token_id or 0

    @torch.inference_mode()
    def infer(paths):
        rows = []
        for f, _, prompt in paths:
            y = sound.decode(f.read_bytes())
            waveform = np.interp(
                np.arange(round(len(y) * proc.config.mel_sr / sound.SR))
                * sound.SR
                / proc.config.mel_sr,
                np.arange(len(y)),
                y,
            ).astype("f")
            rows.append(
                proc(
                    text=prompt,
                    audios=[waveform],
                    return_tensors="pt",
                )
            )
        data = {
            k: v.to(device) for k, v in collate(rows, torch, pad_id, proc.audio_token_id).items()
        }
        data["audio_data"] = data["audio_data"].to(model.dtype)
        tokens = model.generate(**data, max_new_tokens=100, do_sample=False, pad_token_id=pad_id)
        return [
            proc.decode(row[data["input_ids"].shape[1] :], skip_special_tokens=True)
            for row in tokens
        ]

    def free():
        if device == "cpu":
            return 0
        return (
            torch.cuda.mem_get_info()[0]
            + torch.cuda.memory_reserved()
            - torch.cuda.memory_allocated()
        ) / 2**30

    yield from schedule(
        files, infer, free, torch.cuda.empty_cache, torch.cuda.OutOfMemoryError, cap
    )


def analyze(folder, model_name, cap, mode="auto", score=False):
    prompt = (
        "Rate the naturalness of this spoken performance from 0 to 100. First output SCORE= followed by an integer. Then describe voice, emotion, pace and delivery in one short sentence."
        if score
        else "Describe the voice, emotion, pace, pauses and delivery of this dialogue in one short sentence."
    )
    files = []
    for f in sorted(folder.glob("*.wav")):
        with wave.open(str(f)) as w:
            files.append(((f, None, prompt), w.getnframes() / w.getframerate()))
    if not files:
        raise ValueError("No WAV files")
    output = folder.parent / (folder.name + "-" + model_name + ".jsonl")
    with output.open("x", encoding="utf-8") as writer:
        for batch in batches(files, model_name, cap, mode):
            for (file, _, _), note, n in batch:
                match = re.fullmatch(r"\s*SCORE=([0-9]{1,3})\b.*", note, re.S) if score else None
                value = int(match[1]) if match and int(match[1]) <= 100 else None
                digest = hashlib.sha256(file.read_bytes()).hexdigest()
                print(
                    json.dumps(
                        dict(file=file.name, sha256=digest, batch=n, note=note, score=value),
                        ensure_ascii=False,
                    ),
                    file=writer,
                    flush=True,
                )
            print("Batch", n, file.name, flush=True)
    return output
