"""Create team-scoped seed SQL from a completed fit-cursive report, without publishing."""
import argparse
import csv
import hashlib
import json
from pathlib import Path


def quote(text):
    return "'" + text.replace("'", "''") + "'"


def seed(folder, team, file):
    with (folder / 'priority.csv').open(encoding='utf-8-sig') as f:
        priority = {row['id']: row['review'] for row in csv.DictReader(f)}
    inputs = {r['kage']: r for r in json.loads((folder / 'inputs.json').read_text())}
    for row in json.loads((folder / 'results.json').read_text()):
        glyph = row['id']
        inp = inputs[glyph]
        if (row['cp'], str(row['gid'])) != (inp['cp'], inp['gid']):
            raise ValueError('Reference mismatch for ' + glyph)
        images = json.loads((folder / 'previews' / (row['cp'][2:] + '.json')).read_text())
        source = dict(brush=row['brush'], initial_brush=row.get('initial_brush'),
                      fallback=row['fallback'], gid=row['gid'],
                      reference=images['reference'], standard=images['smooth' if row['use_smooth'] else 'opt'], flags=priority.get(glyph, ''),
                      original=inp['raw'], dependencies=inp['deps'],
                      model='fit-cursive/refine-1' if row.get('initial_brush') else 'fit-cursive/1')
        payload = json.dumps(source, separators=(',', ':'), sort_keys=True, allow_nan=False)
        digest = hashlib.sha256(payload.encode()).hexdigest()
        values = (quote(team), quote(glyph), quote(digest), quote(row['cp']),
                  str(int(glyph in priority)), str(row['metrics']['variable']['iou256']), quote(payload))
        print("INSERT INTO cursive_sources(team,glyph,source_hash,cp,priority,score,source) VALUES("
              + ",".join(values) + ") ON CONFLICT(team,glyph) DO NOTHING;", file=file)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--team', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    with args.output.open('w', encoding='utf-8') as f:
        seed(args.folder, args.team, f)
