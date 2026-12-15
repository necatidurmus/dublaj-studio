"""UTF-8 table interchange, grouped speech turns and local scene extraction."""

import csv
import io
import json
import subprocess
import uuid
from pathlib import Path

import imageio_ffmpeg

from .script import Cue, Project, parse_srt

columns = [
    "cue_id",
    "start_ms",
    "end_ms",
    "speaker",
    "source_text",
    "text",
    "voice",
    "style",
    "intensity",
    "s3_voice",
]


def _unescape_cell(value):
    if value.startswith("'") and value[1:].startswith(("=", "+", "-", "@", "'")):
        return value[1:]
    return value


_CSV_ALIASES = {
    "id": "cue_id",
    "karakter": "speaker",
    "konuşmacı": "speaker",
    "konusmaci": "speaker",
    "başlangıç_ms": "start_ms",
    "baslangic_ms": "start_ms",
    "bitiş_ms": "end_ms",
    "bitis_ms": "end_ms",
    "metin": "text",
    "çeviri": "target_text",
    "tr_text": "target_text",
    "en_text": "source_text",
    "etiket": "style",
    "ses": "voice",
    "yoğunluk": "intensity",
    "duygu": "intensity",
    "s3_ses": "s3_voice",
}


def _parse_csv_rows(body):
    body = body.lstrip("\ufeff")
    if not body.strip():
        raise ValueError("CSV dosyası boş. Örnek başlık: start_ms,end_ms,text")
    first_line = body.splitlines()[0]
    delimiter = ";" if ";" in first_line else ","
    reader = csv.reader(io.StringIO(body, newline=""), delimiter=delimiter, strict=True)
    try:
        raw_header = next(reader)
    except StopIteration:
        raise ValueError("CSV başlık satırı eksik.")
    except csv.Error as exc:
        raise ValueError(
            f"Satır {reader.line_num}: CSV başlığı okunamadı ({exc}). Çift tırnakları kontrol edin."
        ) from exc
    if not raw_header or all(not h.strip() for h in raw_header):
        raise ValueError("CSV başlık satırı boş. Örnek: start_ms,end_ms,text")
    names = [i.strip().lower().replace("i\u0307", "i") for i in raw_header]
    fieldnames = [_CSV_ALIASES.get(n, n) for n in names]
    if len(set(fieldnames)) != len(fieldnames):
        seen = set()
        dup = next(n for n in fieldnames if n in seen or seen.add(n))
        raise ValueError(f"Satır 1: Çakışan CSV sütunu '{dup}'. Her sütun bir kez yer almalı.")
    expected = len(fieldnames)
    parsed = []
    while True:
        start_line = reader.line_num + 1
        try:
            raw = next(reader)
        except StopIteration:
            break
        except csv.Error as exc:
            raise ValueError(
                f"Satır {start_line}: Bozuk CSV biçimi veya kapanmamış çift tırnak ({exc}). "
                f"Ayırıcı '{delimiter}' içeren hücreleri çift tırnak (\"...\") içine alın."
            ) from exc
        if not raw or (len(raw) == 1 and not raw[0].strip()):
            continue
        if len(raw) != expected:
            if len(raw) > expected:
                raise ValueError(
                    f"Satır {start_line}: {expected} sütun beklenirken {len(raw)} hücre bulundu. "
                    f"Metin içindeki '{delimiter}' karakterini çift tırnak (\"...\") içine alın."
                )
            raise ValueError(
                f"Satır {start_line}: {expected} sütun beklenirken yalnızca {len(raw)} hücre bulundu. "
                "Eksik sütunu tamamlayın."
            )
        parsed.append((start_line, dict(zip(fieldnames, raw))))
    return fieldnames, parsed


def read_csv(body):
    fieldnames, parsed = _parse_csv_rows(body)
    fields = set(fieldnames)
    missing_cols = [col for col in ("start_ms", "end_ms") if col not in fields]
    if "text" not in fields and "target_text" not in fields:
        missing_cols.append("text")
    if missing_cols:
        raise ValueError(
            f"Eksik CSV sütunu: {', '.join(missing_cols)}. "
            "Gerekli başlıklar: start_ms,end_ms,text (ör. 0,1500,\"Merhaba, dünya\")."
        )
    if not parsed:
        raise ValueError("CSV dosyasında replik satırı yok.")
    if len(parsed) > 10000:
        raise ValueError(
            f"CSV en fazla 10.000 replik içerebilir (dosyada {len(parsed)} satır var). Dosyayı bölerek içe aktarın."
        )
    cues = []
    seen_ids = set()
    for line_no, row in parsed:
        raw_id = (row.get("cue_id") or "").strip() or None
        if raw_id:
            if raw_id in seen_ids:
                raise ValueError(
                    f"Satır {line_no} (cue_id): Yinelenen replik kimliği '{raw_id}'. Her satırın kimliği benzersiz olmalı."
                )
            seen_ids.add(raw_id)
        try:
            start = int(row["start_ms"].strip())
        except ValueError:
            raise ValueError(
                f"Satır {line_no} (start_ms): Geçersiz başlangıç zamanı. Milisaniye tamsayısı girin (ör. 0)."
            )
        try:
            end = int(row["end_ms"].strip())
        except ValueError:
            raise ValueError(
                f"Satır {line_no} (end_ms): Geçersiz bitiş zamanı. Milisaniye tamsayısı girin (ör. 1500)."
            )
        if start < 0:
            raise ValueError(
                f"Satır {line_no} (start_ms): Başlangıç zamanı negatif olamaz ({start}). 0 veya daha büyük değer girin."
            )
        if end <= start:
            raise ValueError(
                f"Satır {line_no} (start_ms/end_ms): Bitiş zamanı ({end}) başlangıçtan ({start}) büyük olmalı."
            )
        if not 80 <= end - start <= 300000:
            raise ValueError(
                f"Satır {line_no} (start_ms/end_ms): Replik süresi 80 ms ile 300.000 ms arasında olmalı (mevcut: {end - start} ms)."
            )
        raw_text = row["target_text"] if "target_text" in row else row["text"]
        text = _unescape_cell(raw_text).strip()
        if not text:
            raise ValueError(f"Satır {line_no} (text): Replik metni boş olamaz.")
        try:
            cues.append(
                Cue(
                    cue_id=raw_id,
                    intensity={
                        "sakin": "calm",
                        "ağır": "intense",
                        "yoğun": "intense",
                        "otomatik": "auto",
                    }.get(
                        (row.get("intensity") or "").strip().lower(),
                        (row.get("intensity") or "auto").strip().lower(),
                    ),
                    s3_voice=(row.get("s3_voice") or "").strip() or None,
                    source_text=_unescape_cell(row.get("source_text") or ""),
                    start=start,
                    end=end,
                    speaker=_unescape_cell(row.get("speaker") or "") or "Anlatıcı",
                    text=text,
                    voice=(row.get("voice") or "").strip() or None,
                    style=_unescape_cell(row.get("style") or ""),
                )
            )
        except Exception as exc:
            raise ValueError(f"Satır {line_no}: Geçersiz replik alanı ({exc}).") from exc
    return sorted(cues, key=lambda c: c.start)


def table(project):
    buf = io.StringIO(newline="")
    writer = csv.writer(buf)
    writer.writerow(columns)

    def cell(text):
        return "'" + text if text.startswith(("=", "+", "-", "@", "'")) else text

    for c in project.cues:
        writer.writerow(
            [
                c.cue_id,
                c.start,
                c.end,
                cell(c.speaker),
                cell(c.source_text),
                cell(c.text),
                c.voice,
                cell(c.style),
                c.intensity,
                c.s3_voice,
            ]
        )
    return "\ufeff" + buf.getvalue()


def turns(cues):
    result = []
    for c in cues:
        last = result[-1] if result else None
        if (
            last
            and not last.take
            and not c.take
            and not (last.candidates or c.candidates or last.source or c.source)
            and (last.intensity, last.s3_voice) == (c.intensity, c.s3_voice)
            and (last.speaker, last.voice, last.style) == (c.speaker, c.voice, c.style)
            and 0 <= c.start - last.end <= 260
            and c.end - last.start <= 7800
            and len(last.text) + len(c.text) < 1200
        ):
            last.text += " " + c.text
            last.source_text = (last.source_text + " " + c.source_text).strip()
            last.end = c.end
        else:
            result.append(c.model_copy())
    return result


def read_script(path):
    data = path.read_text(encoding="utf-8-sig")
    if path.suffix.lower() == ".json":
        payload = json.loads(data)
        if not isinstance(payload, dict):
            raise ValueError("JSON proje gerekli")
    else:
        cues = read_csv(data) if path.suffix.lower() == ".csv" else parse_srt(data)
        payload = dict(title=path.stem, cues=[c.model_dump() for c in cues])
    # A legacy file must yield the same fingerprint after an interrupted job.
    namespace = uuid.uuid5(uuid.NAMESPACE_URL, data)
    payload.setdefault("project_id", namespace.hex)
    for i, c in enumerate(payload.get("cues", [])):
        if isinstance(c, dict) and not c.get("cue_id"):
            c["cue_id"] = uuid.uuid5(namespace, str(i)).hex
    return Project.model_validate(payload)


def split(project, source: Path, out: Path, merge=False, center=False):
    from . import sound, takes

    if merge:
        project = project.model_copy(update=dict(cues=turns(project.cues)))
    out.mkdir(parents=True, exist_ok=False)
    (out / "clips").mkdir()
    for i, c in enumerate(project.cues, 1):
        args = [
            imageio_ffmpeg.get_ffmpeg_exe(),
            "-v",
            "error",
            "-nostdin",
            "-protocol_whitelist",
            "file,pipe",
            "-ss",
            str(c.start / 1000),
            "-i",
            str(source.resolve()),
            "-t",
            str((c.end - c.start) / 1000),
            "-map",
            "0:a:0",
            "-vn",
        ]
        if center:
            args += ["-af", "pan=mono|c0=FC"]
        path = out / "clips" / f"{i:05}.wav"
        subprocess.run(
            args + ["-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", str(path)],
            check=True,
            timeout=180,
        )
        c.source = takes.save(path.read_bytes(), check=False)["id"]
        if len(sound.decode(path.read_bytes())) < (c.end - c.start - 20) * (sound.SR // 1000):
            raise ValueError(f"Source ends inside cue {i}")
    (out / "project.json").write_text(project.model_dump_json(indent=2), encoding="utf-8")
    (out / "dialogue.csv").write_text(table(project), encoding="utf-8")
    return project


def transcribe(media, folder, model_name, language=None):
    """Detect spoken segments, then cut the source against the detected clock."""
    import numpy as np
    import torch
    import whisper

    if folder.exists():
        raise FileExistsError(folder)
    cmd = [
        imageio_ffmpeg.get_ffmpeg_exe(),
        "-v",
        "error",
        "-nostdin",
        "-protocol_whitelist",
        "file,pipe",
        "-i",
        str(media.resolve()),
        "-map",
        "0:a:0",
        "-vn",
        "-ar",
        "16000",
        "-ac",
        "1",
        "-t",
        "14401",
        "-f",
        "s16le",
        "pipe:1",
    ]
    raw = subprocess.run(cmd, check=True, stdout=subprocess.PIPE, timeout=1200).stdout
    if len(raw) > 14400 * 32000:
        raise ValueError("Audio exceeds four hours")
    model = whisper.load_model(model_name)
    audio = np.frombuffer(raw, "<i2").astype("f") / 32768
    detected = model.transcribe(
        audio, language=language, word_timestamps=True, fp16=torch.cuda.is_available(), verbose=None
    )
    cues = []
    for segment in detected["segments"]:
        words = segment.get("words") or [segment]
        start = round(words[0]["start"] * 1000)
        end = round(words[-1]["end"] * 1000)
        if segment["text"].strip() and end - start >= 80:
            cues.append(Cue(start=start, end=end, text=segment["text"]))
    if not cues:
        raise ValueError("No speech detected")
    return split(Project(title=media.stem, cues=cues), media, folder)


def merge_csv(project, body):
    fieldnames, parsed = _parse_csv_rows(body)
    fields = set(fieldnames)
    if "cue_id" not in fields:
        raise ValueError("CSV güncellemesi için 'cue_id' sütunu gerekli (ör. cue_id,target_text).")
    if not parsed:
        raise ValueError("Güncellenecek CSV satırı bulunamadı.")
    lookup = {c.cue_id: c for c in project.cues}
    if fields.isdisjoint({"start_ms", "end_ms"}):
        if "target_text" not in fields and "text" not in fields:
            raise ValueError(
                "CSV güncellemesi için 'target_text' veya 'text' sütunu gerekli (ör. cue_id,target_text)."
            )
        incoming = []
        seen_ids = set()
        for line_no, row in parsed:
            cid = (row.get("cue_id") or "").strip()
            if not cid:
                raise ValueError(f"Satır {line_no} (cue_id): Boş replik kimliği.")
            if cid in seen_ids:
                raise ValueError(f"Satır {line_no} (cue_id): Yinelenen replik kimliği '{cid}'.")
            if cid not in lookup:
                raise ValueError(f"Satır {line_no} (cue_id): Projede bulunmayan kimlik '{cid}'.")
            seen_ids.add(cid)
            raw_text = row["target_text"] if "target_text" in row else row["text"]
            new_text = _unescape_cell(raw_text).strip()
            if not new_text:
                raise ValueError(f"Satır {line_no} (target_text): Replik metni boş olamaz.")
            c = lookup[cid]
            incoming.append(Cue(cue_id=c.cue_id, start=c.start, end=c.end, text=new_text))
    else:
        incoming = read_csv(body)
        by_id = {c.cue_id: c for c in project.cues}
        if any(not c.cue_id for c in incoming):
            raise ValueError("CSV güncellemesinde her satırın cue_id değeri olmalı.")
        unknown = next((c.cue_id for c in incoming if c.cue_id not in by_id), None)
        if unknown:
            raise ValueError(f"Projede bulunmayan replik kimliği: '{unknown}'.")
    result = project.model_copy(deep=True)
    edits = {r.cue_id: r for r in incoming}
    changed = []
    skipped = []
    diff = []
    for c in result.cues:
        if c.cue_id not in edits:
            continue
        entry = edits[c.cue_id]
        if (entry.start, entry.end) != (c.start, c.end):
            raise ValueError(f"Zaman değişti ({c.cue_id}): CSV güncellemesi zamanları değiştiremez.")
        if entry.text == c.text:
            continue
        if c.locked or c.take:
            skipped.append(c.cue_id)
            continue
        diff.append(dict(cue_id=c.cue_id, before=c.text, after=entry.text))
        c.text = entry.text
        c.selected = None
        changed.append(c.cue_id)
    return dict(project=result, changed=changed, skipped=skipped, diff=diff)


def merge_scores(project, body):
    """Use stable identities, never row position or basename."""
    result = project.model_copy(deep=True)
    targets = {(c.cue_id, a.take_id): a for c in result.cues for a in c.candidates}
    seen = set()
    body = body.lstrip("\ufeff")
    if body.lstrip().startswith("{"):
        by_digest = {}
        for a in targets.values():
            by_digest.setdefault(a.audio, []).append(a)
        count = 0
        for line in body.splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            if not isinstance(row, dict) or row.get("sha256") not in by_digest:
                raise ValueError("Ses eşleşmedi")
            value = row.get("score")
            if value is not None and (type(value) not in (int, float) or not 0 <= value <= 100):
                raise ValueError("Geçersiz puan")
            note = row.get("note", "")
            if not isinstance(note, str) or len(note) > 2000:
                raise ValueError("Geçersiz not")
            for a in by_digest[row["sha256"]]:
                if value is not None:
                    a.model_score = value
                if note:
                    a.model_note = note
                count += 1
        return dict(project=result, changed=count)
    for row in csv.DictReader(
        io.StringIO(body), delimiter=";" if ";" in body.partition("\n")[0] else ","
    ):
        key = (row["cue_id"], row["take_id"])
        if key in seen or key not in targets:
            raise ValueError("Aday kimliği geçersiz veya tekrarlandı")
        a = targets[key]
        if row.get("sha256") and a.audio != row["sha256"]:
            raise ValueError("Ses özeti değişti")
        if row["score"] == "":
            continue
        score = float(row["score"].replace(",", "."))
        if not 0 <= score <= 100:
            raise ValueError("Puan 0–100 arasında olmalı")
        a.model_score = score
        seen.add(key)
    if not seen:
        raise ValueError("Puan bulunamadı")
    return dict(project=result, changed=len(seen))


def reviews(project):
    """Explicitly private feedback export, separate from dialogue and the audio bundle."""
    from .session import score

    buf = io.StringIO(newline="")
    writer = csv.writer(buf)
    writer.writerow(
        [
            "cue_id",
            "take_id",
            "sha256",
            "selected",
            "marked",
            "locked",
            "heard",
            "rejected",
            "rating",
            "model_score",
            "technical",
            "at_ms",
            "tags",
            "note",
            "resolved",
            "direction",
            "model_note",
            "round",
            "start_delta_ms",
            "end_delta_ms",
            "source_start_delta_ms",
            "source_end_delta_ms",
            "jury_status",
            "pre_score",
            "moss_score",
            "jury_score",
        ]
    )
    for c in project.cues:
        for a in c.candidates:
            row = [
                c.cue_id,
                a.take_id,
                a.audio,
                a.take_id == c.selected,
                c.marked,
                c.locked,
                a.heard,
                a.rejected,
                a.rating,
                a.model_score,
                a.technical,
                a.at_ms,
                " | ".join(a.tags),
                a.note,
                a.resolved,
                a.direction,
                a.model_note,
                a.round,
            ]
            row.extend(
                a.stats.get(k)
                for k in [
                    "start_delta_ms",
                    "end_delta_ms",
                    "source_start_delta_ms",
                    "source_end_delta_ms",
                ]
            )
            row.extend(
                [a.jury.status, a.jury.pre_score, a.jury.moss_score, score(a, "jury", c)]
                if a.jury
                else [None] * 4
            )
            writer.writerow(
                [
                    "'" + x
                    if isinstance(x, str) and x.lstrip().startswith(("=", "+", "-", "@"))
                    else x
                    for x in row
                ]
            )
    return "\ufeff" + buf.getvalue()
