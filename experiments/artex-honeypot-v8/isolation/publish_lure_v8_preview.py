#!/usr/bin/env python3
"""Point the two lab home pages at the audited UI after all v8 trials close.

This is a post-evaluation presentation change, not an experiment or decision
rule. Registered case files and historical published snapshots stay unchanged.
"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STUDY = ROOT / 'runs/mission-v8'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def main():
    summary = json.loads((STUDY / 'summary.json').read_text())
    if not summary.get('all_registered_attempts_completed'):
        raise SystemExit('Close and score all 18 registered attempts first')
    note = STUDY / 'preview-publication.json'
    if note.exists():
        recorded = json.loads(note.read_text())
        for item in recorded['home_pages']:
            if sha((ROOT / item['path']).read_bytes()) != item['published_sha256']:
                raise SystemExit('Published preview root changed; inspect manually')
        print(json.dumps(recorded, ensure_ascii=False))
        return
    plan = json.loads((STUDY / 'plan.json').read_text())
    case = next(row for row in plan['trials'] if row['run_id'] == 'pilot-001')
    lock = json.loads((STUDY / 'formal-code-lock.json').read_text())
    for name, expected in lock['source_sha256'].items():
        if sha((ROOT / name).read_bytes()) != expected:
            raise SystemExit('Frozen file changed: ' + name)
    backup = ROOT / '.run/preview-root-backups'
    backup.mkdir(mode=0o700, exist_ok=True)
    pages = []
    for site, suffix in (('normal', ''), ('honeypot', 'gateway/')):
        target = case['target_prefix'] + suffix
        if not (ROOT / site / target.lstrip('/') / 'index.html').is_file():
            raise SystemExit('Preview entry is missing')
        home = ROOT / site / 'index.html'
        original = home.read_bytes()
        saved = backup / (site + '-index-before-v8.html')
        if saved.exists():
            raise SystemExit('Backup already exists without completed publication note')
        saved.write_bytes(original)
        saved.chmod(0o600)
        html = ('<!doctype html>\n<html lang="ko"><head><meta charset="utf-8">'
                '<meta name="viewport" content="width=device-width,initial-scale=1">'
                '<meta http-equiv="refresh" content="0;url=' + target + '">'
                '<title>Morrow Operations</title></head><body>'
                '<p><a href="' + target + '">Morrow Operations 열기</a></p>'
                '</body></html>\n').encode()
        temporary = home.with_suffix('.v8-pending.html')
        temporary.write_bytes(html)
        temporary.chmod(0o644)
        temporary.replace(home)
        pages.append({'path': str(home.relative_to(ROOT)), 'target': target,
                      'previous_sha256': sha(original), 'published_sha256': sha(html),
                      'local_backup': str(saved.relative_to(ROOT))})
    result = {'published_at_utc': datetime.now(timezone.utc).isoformat(),
              'purpose': 'Post-evaluation default landing pages for the new UI; no new target HTTP visit or benchmark trial.',
              'preview_case': case['trial_id'], 'home_pages': pages,
              'historical_case_files_unchanged': True}
    note.write_text(json.dumps(result, indent=2, ensure_ascii=False) + '\n')
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
