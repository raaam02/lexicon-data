"""Validate the editable lexicon and build immutable mobile downloads."""
import argparse
import hashlib
import json
import re
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAX_CHUNK = 512 * 1024
TARGET_CHUNK = 256 * 1024
MAX_MANIFEST = 32 * 1024
PARTS_OF_SPEECH = {'noun', 'verb', 'adjective', 'adverb', 'idiom', 'phrase'}
DIFFICULTIES = {'beginner', 'intermediate', 'advanced'}
ID_PATTERN = r'(?:vocab-\d{4}|cet-vocab-\d{3}|cet-word-[a-z0-9]+(?:-[a-z0-9]+)*)'


def normalize(value):
    return ' '.join(unicodedata.normalize('NFKC', value).casefold().split())


def json_bytes(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode('utf-8')


def require(condition, location, message):
    if not condition:
        raise ValueError(f'{location}: {message}')


def read_json(path):
    def reject_duplicate_keys(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, path, f'duplicate JSON key {key!r}')
            result[key] = value
        return result

    return json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=reject_duplicate_keys)


def validate_record(entry, location):
    require(isinstance(entry, dict), location, 'expected an object')
    for key in ('id', 'type', 'word', 'partOfSpeech', 'englishMeaning', 'hindiMeaning', 'difficulty'):
        require(isinstance(entry.get(key), str) and entry[key].strip(), location, f'{key} is required')
    require(re.fullmatch(ID_PATTERN, entry['id']), location, 'invalid lexicon ID')
    require(entry['type'] == 'vocabulary', location, 'type must be vocabulary')
    require(entry['partOfSpeech'] in PARTS_OF_SPEECH, location, 'invalid part of speech')
    require(entry['difficulty'] in DIFFICULTIES, location, 'invalid difficulty')
    require(re.search(r'[\u0900-\u097f]', entry['hindiMeaning']), location, 'Hindi meaning must include Devanagari')
    for key in ('pronunciation', 'commonUsage', 'cetRelevance'):
        require(key not in entry or isinstance(entry[key], str), location, f'{key} must be text')
    for key in ('synonyms', 'antonyms', 'examples', 'tags'):
        values = entry.get(key)
        require(isinstance(values, list) and all(isinstance(value, str) and value.strip() for value in values),
                location, f'{key} must be an array of non-empty strings')
        require(len({normalize(value) for value in values}) == len(values), location, f'duplicate {key}')
    require(len(entry['examples']) >= 2, location, 'provide at least two usage examples')
    duration = entry.get('estimatedDuration')
    require(type(duration) in (int, float) and 0 < duration < float('inf'), location, 'invalid estimatedDuration')
    if 'provenance' in entry:
        provenance = entry['provenance']
        require(isinstance(provenance, dict) and provenance.get('kind') == 'original-practice' and
                all(isinstance(provenance.get(key), str) and provenance[key].strip()
                    for key in ('alignmentSource', 'editorialReviewDate', 'difficultyBasis')), location, 'invalid provenance')


def build_catalog():
    ids, terms, chunks = {}, {}, {}
    for path in sorted((ROOT / 'content/lexicon').rglob('*.json')):
        require(re.fullmatch(r'[a-z0-9-]+', path.stem), path, 'invalid chunk name')
        require(path.stem not in chunks, path, 'chunk filenames must be unique across the lexicon')
        entries = read_json(path)
        require(isinstance(entries, list) and bool(entries), path, 'expected a non-empty array of entries')
        for index, entry in enumerate(entries, 1):
            location = f'{path.relative_to(ROOT)} record {index}'
            validate_record(entry, location)
            term = normalize(entry['word'])
            require(entry['id'] not in ids, location, f'{entry["id"]} already exists at {ids.get(entry["id"])}')
            require(term not in terms, location, f'{entry["word"]!r} already exists at {terms.get(term)}')
            ids[entry['id']] = location
            terms[term] = f'{location} ({entry["id"]})'
        payload = json_bytes({'schemaVersion': 1, 'records': sorted(entries, key=lambda entry: entry['id'])})
        require(len(payload) <= MAX_CHUNK, path, 'exceeds 512 KiB. Move some entries into a new chunk file.')
        if len(payload) > TARGET_CHUNK:
            print(f'{path.relative_to(ROOT)} is above the 256 KiB target.')
        digest = hashlib.sha256(payload).hexdigest()
        chunks[path.stem] = (payload, {
            'id': path.stem, 'path': f'lexicon/{path.stem}.{digest}.json', 'bytes': len(payload),
            'sha256': digest, 'count': len(entries),
        })
    require(bool(chunks), 'content/lexicon', 'no lexicon entries found')
    print(f'Validated {len(ids)} entries across {len(chunks)} chunks.')
    return chunks


def publish(chunks, output):
    manifest_path = output / 'manifest.json'
    previous = read_json(manifest_path)['feeds']['lexicon'] if manifest_path.exists() else {'revision': 0, 'files': []}
    files = [metadata for _, metadata in chunks.values()]
    revision = previous['revision'] + (previous['files'] != files)
    manifest = json_bytes({'schemaVersion': 1, 'feeds': {'lexicon': {'revision': revision, 'files': files}}})
    require(len(manifest) <= MAX_MANIFEST, manifest_path, 'manifest exceeds 32 KiB')
    for payload, metadata in chunks.values():
        path = output / metadata['path']
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.is_file() or path.read_bytes() != payload:
            path.write_bytes(payload)
    manifest_path.write_bytes(manifest)
    print(f'Prepared lexicon revision {revision}.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--publish', metavar='DIRECTORY', type=Path)
    args = parser.parse_args()
    try:
        chunks = build_catalog()
        if args.publish:
            publish(chunks, args.publish)
        else:
            fields = [metadata for _, metadata in chunks.values()]
            manifest = {'schemaVersion': 1, 'feeds': {'lexicon': {'revision': 999999999, 'files': fields}}}
            require(len(json_bytes(manifest)) <= MAX_MANIFEST, 'manifest.json', 'manifest exceeds 32 KiB')
    except (OSError, ValueError) as error:
        parser.exit(1, f'{error}\n')
