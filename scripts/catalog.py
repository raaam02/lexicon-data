"""Validate the editable lexicon and build immutable mobile downloads."""
import argparse
import hashlib
import json
import re
import subprocess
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



STUDY_FEEDS = {
    'grammar': r'(?:cet-)?grammar-[0-9]+',
    'reading': r'cet-rc-[0-9]+',
    'verbal-ability': r'cet-va-[0-9]+',
    'quizzes': r'cet-quiz-(?:[0-9]+|lex-(?:vocab-[0-9]+|cet-vocab-[0-9]+))',
}
CATEGORIES = {'vocabulary', 'grammar', 'reading', 'verbal-ability', 'mixed'}
VERBAL_TYPES = {'para-jumble', 'sentence-correction', 'fill-in-the-blanks', 'odd-sentence-out', 'error-spotting'}


def require_text(record, keys, location):
    for key in keys:
        require(isinstance(record.get(key), str) and record[key].strip(), location, f'{key} is required')


def require_strings(record, key, location, minimum=0):
    items = record.get(key)
    require(isinstance(items, list) and len(items) >= minimum and
            all(isinstance(item, str) and item.strip() for item in items), location, f'invalid {key}')


def require_original(record, location):
    require('sourcePaper' not in record, location, 'the public feed contains original study material only')
    provenance = record.get('provenance')
    require(isinstance(provenance, dict) and provenance.get('kind') == 'original-practice', location,
            'original-practice provenance is required')
    require_text(provenance, ('alignmentSource', 'editorialReviewDate', 'difficultyBasis'), location)


def require_positive(record, key, location):
    number = record.get(key)
    require(type(number) in (int, float) and 0 < number < float('inf'), location, f'invalid {key}')


def questions_in(feed, lesson):
    if feed == 'grammar':
        return lesson.get('practiceQuestions', [])
    if feed == 'reading':
        return lesson['questions']
    if feed == 'quizzes':
        return [lesson['question']]
    return [lesson]


def validate_options(question, location):
    require_text(question, ('question', 'explanation'), location)
    require_strings(question, 'options', location, 5)
    require(len(question['options']) == len({normalize(x) for x in question['options']}) == 5,
            location, 'expected five distinct options')
    answer = question.get('correctAnswer')
    require(type(answer) is int and 0 <= answer < 5, location, 'answer index is out of range')
    require(question.get('difficulty') in DIFFICULTIES, location, 'invalid difficulty')
    require_original(question, location)


def register_id(ids, identifier, location):
    require(identifier not in ids, location, f'duplicate ID {identifier!r}, already used at {ids.get(identifier)}')
    ids[identifier] = location


def validate_study_record(feed, lesson, location, ids, papers):
    require(isinstance(lesson, dict), location, 'expected a study record object')
    require_text(lesson, ('id', 'type', 'title', 'difficulty'), location)
    require(re.fullmatch(STUDY_FEEDS[feed], lesson['id']), location, f'invalid {feed} ID')
    require(lesson['type'] in VERBAL_TYPES if feed == 'verbal-ability' else
            lesson['type'] == ('quiz' if feed == 'quizzes' else feed), location, 'incorrect record type')
    require(lesson['difficulty'] in DIFFICULTIES, location, 'invalid difficulty')
    require_strings(lesson, 'tags', location)
    require_original(lesson, location)
    register_id(ids, lesson['id'], location)
    if feed == 'reading':
        require_text(lesson, ('passageText',), location)
        require_strings(lesson, 'paragraphs', location, 1)
        require('\n\n'.join(lesson['paragraphs']) == lesson['passageText'], location, 'paragraphs differ from passageText')
        require(lesson.get('lengthCategory') in {'short', 'medium', 'long'}, location, 'invalid passage length category')
        require_positive(lesson, 'estimatedReadingTime', location)
        vocab = lesson.get('importantVocabulary')
        require(isinstance(vocab, list), location, 'invalid importantVocabulary')
        for entry in vocab:
            require(isinstance(entry, dict), location, 'invalid vocabulary support entry')
            require_text(entry, ('word', 'meaning'), location)
            require('hindiMeaning' not in entry or isinstance(entry['hindiMeaning'], str), location, 'invalid Hindi meaning')
        text = normalize(lesson['passageText'])
        require(text not in papers, location, f'duplicate passage at {papers.get(text)}')
        papers[text] = location
        require(isinstance(lesson.get('questions'), list) and 1 <= len(lesson['questions']) <= 8,
                location, 'a passage must have one to eight questions')
    else:
        require_positive(lesson, 'estimatedDuration', location)
    if feed == 'grammar':
        require_text(lesson, ('topic', 'rule', 'explanation', 'differenceExplanation'), location)
        for key, minimum in [('correctExamples', 1), ('incorrectExamples', 1), ('commonMistakes', 0)]:
            require_strings(lesson, key, location, minimum)
        require(isinstance(lesson.get('practiceQuestions', []), list), location, 'invalid practiceQuestions')
    if feed == 'verbal-ability':
        require_text(lesson, ('instruction',), location)
        if 'sentences' in lesson:
            require_strings(lesson, 'sentences', location)
    if feed == 'quizzes':
        require(isinstance(lesson.get('question'), dict), location, 'question is required')
        require(lesson.get('category') in CATEGORIES, location, 'invalid quiz category')
    for question in questions_in(feed, lesson):
        require(isinstance(question, dict), location, 'invalid question')
        validate_options(question, location)
        if feed == 'verbal-ability':
            continue
        require_text(question, ('id', 'category'), location)
        register_id(ids, question['id'], location)
        if feed == 'reading':
            require(re.fullmatch(r'cet-rc-q-[0-9]+-[0-9]+', question['id']) and question.get('passageId') == lesson['id']
                    and question['category'] == 'reading', location, 'RC question must reference its passage')
        elif feed == 'grammar':
            require(re.fullmatch(r'cet-grammar-q-[a-z0-9-]+', question['id']) and question['category'] == 'grammar',
                    location, 'invalid grammar question ID or category')
        else:
            require(re.fullmatch(r'cet-(?:q-[0-9]+|lex-(?:vocab-[0-9]+|cet-vocab-[0-9]+))', question['id'])
                    and question['category'] == lesson['category'], location, 'invalid quiz question ID or category')


def build_study_feeds():
    feeds, ids, papers = {}, {}, {}
    for feed in STUDY_FEEDS:
        chunks = {}
        for source in sorted((ROOT / 'content/study' / feed).glob('*.json')):
            require(re.fullmatch(r'[a-z0-9-]+', source.stem), source, 'invalid chunk name')
            records = read_json(source)
            require(isinstance(records, list) and records, source, 'expected a non-empty array')
            for index, record in enumerate(records, 1):
                validate_study_record(feed, record, f'{source.relative_to(ROOT)} record {index}', ids, papers)
            payload = json_bytes({'schemaVersion': 1, 'records': sorted(records, key=lambda record: record['id'])})
            require(len(payload) <= MAX_CHUNK, source, 'exceeds 512 KiB; split this file into stable chunks')
            if len(payload) > TARGET_CHUNK:
                print(f'{source.relative_to(ROOT)} is above the 256 KiB target.')
            digest = hashlib.sha256(payload).hexdigest()
            chunks[source.stem] = (payload, {
                'id': source.stem, 'path': f'{feed}/{source.stem}.{digest}.json', 'bytes': len(payload),
                'sha256': digest, 'count': len(records),
            })
        require(bool(chunks), feed, 'no study entries found')
        feeds[feed] = chunks
        print(f'Validated {sum(meta["count"] for _, meta in chunks.values())} {feed} records.')
    return feeds


def manifest_bytes(feeds, previous):
    releases = {}
    for feed, chunks in feeds.items():
        old = previous.get(feed, {'revision': 0, 'files': []})
        files = [metadata for _, metadata in chunks.values()]
        releases[feed] = {'revision': old['revision'] + (old['files'] != files), 'files': files}
    manifest = json_bytes({'schemaVersion': 1, 'feeds': releases})
    require(len(manifest) <= MAX_MANIFEST, 'manifest.json', 'manifest exceeds 32 KiB')
    return manifest


def answer_keys(feeds, read_chunk):
    result = {}
    for feed, files in feeds.items():
        if feed not in STUDY_FEEDS:
            continue
        for file in files:
            for lesson in read_chunk(file)['records']:
                for question in questions_in(feed, lesson):
                    result[question['id']] = (question['correctAnswer'], question['options'])
    return result


def verify_answer_history(feeds, previous, read_previous):
    old_keys = answer_keys({feed: details['files'] for feed, details in previous.items()}, read_previous)
    current = {feed: list(chunks.values()) for feed, chunks in feeds.items()}
    keys = answer_keys(current, lambda chunk: json.loads(chunk[0]))
    for identifier in old_keys.keys() & keys.keys():
        require(old_keys[identifier] == keys[identifier], identifier, 'use a new question ID when changing answer options or the key')


def publish(feeds, output):
    manifest_path = output / 'manifest.json'
    previous = read_json(manifest_path)['feeds'] if manifest_path.exists() else {}
    verify_answer_history(feeds, previous, lambda file: read_json(output / file['path']))
    manifest = manifest_bytes(feeds, previous)
    for chunks in feeds.values():
        for payload, metadata in chunks.values():
            path = output / metadata['path']
            path.parent.mkdir(parents=True, exist_ok=True)
            if not path.is_file() or path.read_bytes() != payload:
                path.write_bytes(payload)
    manifest_path.write_bytes(manifest)
    print('Prepared revisions:', ', '.join(f'{feed} {data["revision"]}' for feed, data in json.loads(manifest)['feeds'].items()))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--publish', metavar='DIRECTORY', type=Path)
    parser.add_argument('--compare-ref', metavar='REF')
    args = parser.parse_args()
    try:
        feeds = {'lexicon': build_catalog(), **build_study_feeds()}
        if args.compare_ref:
            def read_ref(path):
                return json.loads(subprocess.check_output(['git', 'show', f'{args.compare_ref}:{path}']))
            verify_answer_history(feeds, read_ref('manifest.json')['feeds'], lambda file: read_ref(file['path']))
        if args.publish:
            publish(feeds, args.publish)
        else:
            manifest_bytes(feeds, {})
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f'{error}\n')
