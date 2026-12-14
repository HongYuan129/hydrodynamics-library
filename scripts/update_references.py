#!/usr/bin/env python3
"""Catalogue newly uploaded PDFs without rewriting existing reference entries."""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
from pathlib import Path
import re
import sys
import time
import unicodedata
from urllib.parse import quote, unquote, urlparse
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

from pypdf import PdfReader

CATEGORIES = {
    'electron-hydrodynamics': 'Electron hydrodynamics',
    'phonon-hydrodynamics': 'Phonon hydrodynamics',
    'coupled-electron-phonon-hydrodynamics': 'Coupled electron–phonon hydrodynamics',
    'relaxon-and-bte': 'Relaxon / solving BTE',
}
LINK = re.compile(r'\[([^\n]*?)\]\(([^)\n]+)\)')
DOI = re.compile(r'10\.\d{4,9}/[-._;()/:A-Z0-9]+', re.I)
ARXIV = re.compile(r'(?:arxiv\s*:\s*|arxiv\.org/(?:abs|pdf)/)([a-z-]+(?:\.[a-z-]+)?/\d{7}|\d{4}\.\d{4,5})(v\d+)?', re.I)
UA = 'HydrodynamicsLibrary/1.0 (https://github.com/HongYuan129/hydrodynamics-library)'


class NeedsReview(Exception):
    pass


def normalized(value):
    return re.sub(r'[^a-z0-9]', '', unicodedata.normalize('NFKD', value).encode('ascii', 'ignore').decode().lower())


def clean(value):
    return ' '.join(html.unescape(re.sub(r'<[^>]+>', '', value)).split())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pdf_files(root):
    result = []
    for category in CATEGORIES:
        for kind in ('theory', 'experiments'):
            folder = root / category / 'references' / kind
            if folder.is_symlink():
                raise NeedsReview(f'Symlink folder is not supported: {folder}')
            if folder.exists():
                result.extend(p for p in folder.iterdir() if p.suffix.lower() == '.pdf' and p.is_file() and not p.is_symlink())
    return sorted(result)


def catalogued(root):
    root = root.resolve()
    result = {}
    for doc in root.glob('*/references/*/zz-README.md'):
        for line in doc.read_text().splitlines():
            for title, href in LINK.findall(line):
                if urlparse(href).scheme or not unquote(href).lower().endswith('.pdf'):
                    continue
                path = (doc.parent / unquote(href)).resolve()
                if path.is_relative_to(root) and path.is_file() and path not in result:
                    result[path] = {'title': title, 'row': line}
    return result


def request(url):
    last = None
    for attempt in range(3):
        try:
            with urlopen(Request(url, headers={'User-Agent': UA}), timeout=15) as response:
                return response.read(4_000_001)
        except Exception as error:
            last = error
            if attempt < 2:
                time.sleep(2 * (attempt + 1))
    raise NeedsReview(f'Metadata service unavailable ({type(last).__name__}); retry later.')


def crossref(identifier):
    data = json.loads(request('https://api.crossref.org/works/' + quote(identifier, safe='')))
    item = data['message']
    date = next((item[k]['date-parts'][0][0] for k in ('published', 'issued', 'published-print', 'published-online') if item.get(k, {}).get('date-parts')), None)
    authors = [clean(', '.join(filter(None, [a.get('family'), a.get('given')])) or a.get('name', '')) for a in item.get('author', [])]
    return {
        'title': clean(item.get('title', [''])[0]), 'authors': authors, 'year': str(date or ''),
        'doi': item['DOI'], 'source': 'https://doi.org/' + item['DOI'],
        'journal': clean(item.get('container-title', [''])[0]),
        'volume': item.get('volume', ''), 'number': item.get('issue', ''),
        'pages': item.get('page', item.get('article-number', '')),
    }


def arxiv(identifier):
    ns = {'a': 'http://www.w3.org/2005/Atom'}
    data = request('https://export.arxiv.org/api/query?id_list=' + quote(identifier, safe=''))
    entry = ET.fromstring(data).find('a:entry', ns)
    if entry is None:
        raise NeedsReview('The arXiv record was not found.')
    title = clean(entry.findtext('a:title', '', ns))
    if title == 'Error':
        raise NeedsReview('The arXiv identifier was not found.')
    published = entry.findtext('a:published', '', ns)
    authors = [clean(x.findtext('a:name', '', ns)) for x in entry.findall('a:author', ns)]
    return {'title': title, 'authors': authors, 'year': published[:4], 'arxiv': identifier,
            'source': 'https://arxiv.org/pdf/' + identifier}


def identify(pdf, override=None, lookup=None):
    try:
        reader = PdfReader(pdf)
        if reader.is_encrypted and not reader.decrypt(''):
            raise NeedsReview('Password-protected PDF; upload an unlocked copy.')
        if not len(reader.pages):
            raise NeedsReview('PDF has no pages.')
        first = reader.pages[0].extract_text() or ''
        last = (reader.pages[-1].extract_text() or '') if len(reader.pages) > 1 else ''
        meta = str(reader.metadata or '')
    except NeedsReview:
        raise
    except Exception as error:
        raise NeedsReview(f'PDF could not be read ({type(error).__name__}).') from error
    # Do not identify a paper from its bibliography or from a title cited in its body.
    front = re.split(r'\babstract\b|\bI\.\s*INTRODUCTION\b|\b1\.?\s+Introduction\b', first, maxsplit=1, flags=re.I)[0][:4000]
    # Some publishers put the article DOI on a final information sheet.
    search = meta + '\n' + first[:8000] + '\n' + last[-8000:]
    candidates = []
    if override:
        candidates = [('arxiv', m.group(1) + (m.group(2) or '')) for m in ARXIV.finditer(override)]
        if not candidates and re.fullmatch(r'(?:[a-z-]+(?:\.[a-z-]+)?/\d{7}|\d{4}\.\d{4,5})(?:v\d+)?', override, re.I):
            candidates = [('arxiv', override)]
        if not candidates:
            candidates = [('doi', m.group().rstrip('.,;')) for m in DOI.finditer(override)]
        if len(candidates) != 1:
            raise NeedsReview('Supply one DOI or arXiv identifier.')
    else:
        candidates += [('doi', m.group().rstrip('.,;')) for m in DOI.finditer(search)]
        candidates += [('arxiv', m.group(1) + (m.group(2) or '')) for m in ARXIV.finditer(search)]
    candidates = list(dict.fromkeys(candidates))[:6]
    if not candidates:
        raise NeedsReview('No DOI/arXiv identifier found. Supply the paper identifier in Run workflow.')
    verified, errors = {}, []
    for kind, identifier in candidates:
        try:
            record = lookup(kind, identifier) if lookup else (arxiv(identifier) if kind == 'arxiv' else crossref(identifier))
            if not record['title'] or not record['authors'] or not re.fullmatch(r'\d{4}', record['year']):
                continue
            title = normalized(record['title'])
            pdf_title = normalized(str((reader.metadata or {}).get('/Title', '')))
            matches = len(title) >= 15 and (title in normalized(front) or title == pdf_title or title == normalized(pdf.stem))
            if override or matches:
                verified.setdefault(title, record)
        except Exception as error:
            errors.append(str(error))
    if len(verified) == 1:
        return next(iter(verified.values()))
    if len(verified) > 1:
        raise NeedsReview('Multiple paper identities matched; supply the intended DOI/arXiv identifier.')
    raise NeedsReview(errors[0] if errors else 'Identifier metadata did not match the paper title; supply its DOI/arXiv identifier.')


def filename(title):
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', ' – ', clean(title)).strip(' .')
    if not name or len((name + '.pdf').encode()) > 240:
        raise NeedsReview('The verified title cannot be used safely as a filename; shorten the title manually.')
    return name + '.pdf'


def latex(value):
    value = str(value).replace('\\', r'\textbackslash{}')
    return re.sub(r'([%&#_{}])', r'\\\1', value)


def add_bib(text, record):
    if record.get('doi') and re.search(r'\bdoi\s*=\s*[{\"]\s*' + re.escape(record['doi']) + r'\s*[}\"]', text, re.I):
        return text
    if record.get('arxiv'):
        base = re.sub(r'v\d+$', '', record['arxiv'])
        if re.search(r'\beprint\s*=\s*[{\"]\s*' + re.escape(base) + r'(?:v\d+)?\s*[}\"]', text, re.I):
            return text
    identity = record.get('doi', record.get('arxiv', record['source'])).lower()
    key = 'ref' + record['year'] + hashlib.sha256(identity.encode()).hexdigest()[:10]
    if re.search(r'@\w+\{' + re.escape(key) + ',', text):
        return text
    fields = {'title': record['title'], 'author': ' and '.join(record['authors']), 'year': record['year']}
    fields.update({k: record[k] for k in ('journal', 'volume', 'number', 'pages', 'doi') if record.get(k)})
    if record.get('arxiv'):
        fields.update(howpublished='arXiv preprint', eprint=record['arxiv'], archivePrefix='arXiv')
    fields['url'] = record['source']
    entry = '@' + ('misc' if record.get('arxiv') else 'article') + '{' + key + ',\n'
    entry += ',\n'.join('  ' + k + ' = {' + (v if k in ('doi', 'url', 'eprint') else latex(v)) + '}' for k, v in fields.items())
    return text.rstrip() + '\n\n' + entry + '\n}\n'


def row(record, name):
    title = record['title'].replace('|', '&#124;').replace('[', '&#91;').replace(']', '&#93;')
    pdf = quote(name, safe='')
    author = record['authors'][0].split(',')[0] + (' et al.' if len(record['authors']) > 1 else '')
    label = (author + ' (' + record['year'] + ').').replace('|', '&#124;')
    source = record['source'].replace('(', '%28').replace(')', '%29')
    return f'| [{title}]({pdf}) — {label} | [**Open PDF**]({pdf}) | [**Original source**]({source}) |'


def append_row(doc, new_row):
    if not doc.exists():
        category = CATEGORIES[doc.parents[2].name]
        doc.write_text(f'# {category}: {doc.parent.name}\n\n[**Add a paper**](../../../CONTRIBUTING.md)\n\nChoose **Open PDF**. If the preview is blank, return here and choose **Original source**.\n\n| Reference | PDF | Source |\n| --- | --- | --- |\n{new_row}\n\n[All categories](../../../README.md)\n')
        return
    text = doc.read_text()
    marker = '\n[All categories]'
    before, separator, after = text.partition(marker)
    # A separate small section preserves the established ordering and scope headings.
    if '## Newly added' not in before:
        before = before.rstrip() + '\n\n## Newly added\n\n| Reference | PDF | Source |\n| --- | --- | --- |'
    doc.write_text(before.rstrip() + '\n' + new_row + '\n\n' + (separator.lstrip('\n') + after if separator else '') + '\n')


def update_root(root, sources):
    doc = root / 'README.md'
    text = doc.read_text()
    known = catalogued(root)
    identities = {}
    for pdf, entry in known.items():
        identity = sources.get(pdf.name, digest(pdf)).lower()
        identity = re.sub(r'(arxiv\.org/(?:abs|pdf)/.*)v\d+$', r'\1', identity)
        identities[identity] = entry['title']
    supplements = sum(bool(re.match(r'^(?:↳\s*)?(?:addendum|erratum|correction)', t, re.I)) for t in identities.values())
    count = len(identities) - supplements
    count_line = f'**{count} papers**' + (f', plus **{supplements} addendum' + ('/correction' if supplements == 1 else '/corrections') + '**' if supplements else '') + '. [Download BibTeX](bibliography.bib).'
    # Leave the existing prose untouched when the inventory count has not changed.
    current = re.search(r'\*\*(\d+) papers\*\*', text)
    old_supplements = re.search(r'plus \*\*(one|\d+)', text)
    old_supplement_count = (1 if old_supplements.group(1) == 'one' else int(old_supplements.group(1))) if old_supplements else 0
    if current and (int(current.group(1)) != count or old_supplement_count != supplements):
        text = re.sub(r'^\*\*\d+ papers\*\*.*$', count_line, text, flags=re.M)
    for category, label in CATEGORIES.items():
        for kind, col in [('theory', 2), ('experiments', 3)]:
            index = root / category / 'references' / kind / 'zz-README.md'
            if index.exists() and any(p.parent == index.parent for p in known):
                lines = text.splitlines()
                for i, line in enumerate(lines):
                    if line.startswith('| ' + label + ' |'):
                        cells = line.split('|')
                        if cells[col].strip() == '—':
                            cells[col] = ' [Papers](' + index.relative_to(root).as_posix() + ') '
                            lines[i] = '|'.join(cells)
                text = '\n'.join(lines) + '\n'
    if text != doc.read_text():
        doc.write_text(text)


def process(root, paper=None, identifier=None, lookup=None):
    root = root.resolve()
    if bool(paper) != bool(identifier):
        raise NeedsReview('For a manual correction, supply both paper path and identifier.')
    sources_path = root / 'paper-sources.json'
    sources = json.loads(sources_path.read_text())
    known = catalogued(root)
    hashes = {}
    for pdf, entry in known.items():
        hashes.setdefault(digest(pdf), []).append((pdf, entry))
    pending, added = [], []
    candidates = [p for p in pdf_files(root) if p.resolve() not in known]
    if paper:
        target = (root / paper).resolve()
        if target not in candidates:
            raise NeedsReview('Paper path must point to an unlisted PDF in a category’s theory/experiments folder.')
    bib_path = root / 'bibliography.bib'
    bib = bib_path.read_text()
    for pdf in candidates:
        original_path = pdf.relative_to(root).as_posix()
        try:
            fingerprint = digest(pdf)
            copies = hashes.get(fingerprint, [])
            if any(old.parent == pdf.parent for old, _ in copies):
                raise NeedsReview('An identical PDF is already listed in this folder; keep one copy.')
            if copies:
                old, entry = copies[0]
                name = old.name
                if old.name not in sources:
                    raise NeedsReview('The existing copy has no verified source link.')
                source = sources[old.name]
                # The stored row already has verified author/year information and optional summary.
                new_row = entry['row'].replace(quote(old.name, safe=''), quote(name, safe=''))
                record = None
            else:
                record = identify(pdf, identifier if original_path == paper else None, lookup)
                name = filename(record['title'])
                source = record['source']
                if any(p.parent == pdf.parent and sources.get(p.name, '').lower() == source.lower() for p in known):
                    raise NeedsReview('This paper is already listed in the folder; review the new version manually.')
                new_row = row(record, name)
            destination = pdf.with_name(name)
            if destination != pdf and destination.exists():
                raise NeedsReview('The title filename already exists; no file was overwritten.')
            if name in sources and sources[name].lower() != source.lower():
                raise NeedsReview('This filename already has a different source; review the paper identity.')
            if record:
                bib = add_bib(bib, record)
            if destination != pdf:
                pdf.rename(destination)
            sources[name] = source
            append_row(destination.parent / 'zz-README.md', new_row)
            known[destination] = {'title': record['title'] if record else entry['title'], 'row': new_row}
            hashes.setdefault(fingerprint, []).append((destination, known[destination]))
            added.append(destination.relative_to(root).as_posix())
        except NeedsReview as error:
            pending.append({'file': original_path, 'reason': str(error)})
    if bib != bib_path.read_text():
        bib_path.write_text(bib)
    new_sources = json.dumps(sources, ensure_ascii=False, indent=2) + '\n'
    if new_sources != sources_path.read_text():
        sources_path.write_text(new_sources)
    update_root(root, sources)
    return {'added': added, 'pending': pending, 'listed_paths': len(catalogued(root))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--paper', default=os.environ.get('PAPER_PATH') or None)
    parser.add_argument('--identifier', default=os.environ.get('PAPER_IDENTIFIER') or None)
    args = parser.parse_args()
    try:
        report = process(args.root, args.paper, args.identifier)
    except NeedsReview as error:
        print(str(error), file=sys.stderr)
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    # Set this only after the complete update returns. A crash must never publish
    # partially written catalogue data; identified papers may publish alongside
    # unresolved uploads, which remain untouched and are reported below.
    if os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'], 'a') as stream:
            stream.write('ready=true\n')
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as stream:
            stream.write(f"## Reference update\n\nAdded {len(report['added'])} catalogue entries. {len(report['pending'])} uploads need review.\n\n")
            for item in report['pending']:
                stream.write('- ' + html.escape(item['file']) + ': ' + html.escape(item['reason']) + '\n')
    return 1 if report['pending'] else 0


if __name__ == '__main__':
    sys.exit(main())
