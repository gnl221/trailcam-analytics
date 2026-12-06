"""SpeciesNet image-level adapter. Original photos and manual labels are immutable here."""
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

from .store import connect, digest

MAPPING = {
    'odocoileus virginianus': 'Deer unknown', 'odocoileus hemionus': 'Deer unknown',
    'canis latrans': 'Coyote', 'vulpes vulpes': 'Fox',
    'urocyon cinereoargenteus': 'Fox', 'procyon lotor': 'Raccoon',
    'homo sapiens': 'Human', 'meleagris gallopavo': 'Turkey',
}
COMMON = {'white-tailed deer': 'Deer unknown', 'mule deer': 'Deer unknown',
          'coyote': 'Coyote', 'red fox': 'Fox', 'gray fox': 'Fox',
          'raccoon': 'Raccoon', 'human': 'Human', 'blank': 'Empty',
          'vehicle': 'Vehicle', 'wild turkey': 'Turkey', 'empty': 'Empty'}


def normalize(prediction, threshold=0.65):
    raw = prediction.get('prediction')
    score = float(prediction.get('prediction_score', -1))
    if prediction.get('failures') or not isinstance(raw, str) or not raw.strip() or not math.isfinite(score) or not 0 <= score <= 1:
        raise ValueError('Missing or failed SpeciesNet prediction')
    fields = [s.strip().lower() for s in raw.split(';')]
    label = COMMON.get(fields[-1], 'Unknown')
    if len(fields) >= 7:
        label = MAPPING.get(' '.join(fields[4:6]), label)
        if label == 'Unknown' and fields[4] and fields[5] and fields[2]:
            label = 'Other'
    if score < threshold:
        label = 'Unknown'
    return label, score, raw


def run_speciesnet(folder, output, data_dir):
    env = os.environ.copy()
    threads = str(max(1, int(env.get('CPU_THREADS', '4'))))
    cache = Path(data_dir).resolve() / 'model-cache'
    cache.mkdir(parents=True, exist_ok=True)
    env.update(OMP_NUM_THREADS=threads, MKL_NUM_THREADS=threads,
               OPENBLAS_NUM_THREADS=threads, CUDA_VISIBLE_DEVICES='',
               XDG_CACHE_HOME=str(cache), HF_HOME=str(cache / 'huggingface'), TORCH_HOME=str(cache / 'torch'),
               KAGGLEHUB_CACHE=str(cache / 'kagglehub'))
    cmd = [sys.executable, '-m', 'speciesnet.scripts.run_model', '--folders',
           str(folder), '--predictions_json', str(output)]
    country = env.get('SPECIES_COUNTRY', '').strip()
    region = env.get('SPECIES_REGION', '').strip()
    if country:
        cmd += ['--country', country]
        if region:
            cmd += ['--admin1_region', region]
    subprocess.run(cmd, env=env, check=True, timeout=int(env.get('INFERENCE_TIMEOUT', '1800')))
    return json.loads(output.read_text())['predictions']


def process_batch(root, db, batch_size=32, threshold=0.65, runner=run_speciesnet):
    root = Path(root).resolve()
    data_dir = Path(db).parent.resolve()
    started = time.monotonic()
    with connect(db) as con:
        rows = con.execute('''SELECT * FROM images WHERE duplicate_of IS NULL
            AND excluded=0 AND ai_state='pending' ORDER BY id LIMIT ?''', (batch_size,)).fetchall()
    results = {'processed': 0, 'ai_errors': 0, 'seconds': 0.0}
    if not rows:
        return results

    def failure(row, message):
        with connect(db) as con:
            con.execute("UPDATE images SET ai_state='error',ai_error=? WHERE id=?", (str(message)[:500], row['id']))
        results['ai_errors'] += 1

    with tempfile.TemporaryDirectory(prefix='inference-', dir=data_dir) as temp:
        folder = Path(temp) / 'photos'
        folder.mkdir()
        staged = {}
        for row in rows:
            source = (root / row['path']).resolve()
            try:
                if not source.is_relative_to(root) or not source.is_file():
                    raise ValueError('Source unavailable')
                name = str(row['id']) + source.suffix.lower()
                target = folder / name
                shutil.copyfile(source, target)
                if digest(target) != row['sha256']:
                    target.unlink()
                    raise ValueError('Source changed since indexing')
                staged[name] = row
            except (OSError, ValueError) as exc:
                failure(row, exc)
        if staged:
            try:
                predictions = runner(folder, Path(temp) / 'predictions.json', data_dir)
                by_name = {Path(p['filepath']).name: p for p in predictions}
            except Exception as exc:
                # Leave pending on infrastructure errors so the next scan can retry.
                raise RuntimeError(f'SpeciesNet batch failed: {exc}') from exc
            for name, row in staged.items():
                try:
                    pred = by_name[name]
                    label, score, raw = normalize(pred, threshold)
                    with connect(db) as con:
                        con.execute('''UPDATE images SET ai_state='done',ai_error=NULL,
                            ai_label=?,ai_score=?,ai_prediction=?,ai_model=?,ai_json=? WHERE id=?''',
                            (label, score, raw, str(pred.get('model_version', 'unknown')), json.dumps(pred), row['id']))
                    results['processed'] += 1
                except (KeyError, ValueError, TypeError) as exc:
                    failure(row, exc)
    results['seconds'] = round(time.monotonic() - started, 2)
    return results
