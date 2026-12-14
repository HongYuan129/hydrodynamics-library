import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from pypdf import PdfWriter
import update_references as u


TITLE = 'Hydrodynamic transport in a model electron fluid'
RECORD = {'title': TITLE, 'authors': ['Example, Alice', 'Author, Bob'], 'year': '2026',
          'doi': '10.9999/test.1', 'source': 'https://doi.org/10.9999/test.1', 'journal': 'Test Journal'}


def make_pdf(path, title=TITLE, identifier='10.9999/test.1'):
    path.parent.mkdir(parents=True, exist_ok=True)
    writer = PdfWriter()
    writer.add_blank_page(width=300, height=300)
    writer.add_metadata({'/Title': title, '/Subject': identifier})
    with path.open('wb') as stream:
        writer.write(stream)


class CatalogueTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.folder = self.root / 'electron-hydrodynamics/references/theory'
        self.folder.mkdir(parents=True)
        (self.root / 'README.md').write_text('# Library\n\n| Category | Theory | Experiments |\n| --- | --- | --- |\n| Electron hydrodynamics | [Papers](electron-hydrodynamics/references/theory/zz-README.md) | — |\n\n**0 papers**. [Download BibTeX](bibliography.bib).\n')
        (self.root / 'bibliography.bib').write_text('')
        (self.root / 'paper-sources.json').write_text('{}\n')

    def lookup(self, kind, identifier):
        self.assertEqual(kind, 'doi')
        self.assertEqual(identifier, '10.9999/test.1')
        return dict(RECORD)

    def snapshot(self):
        return {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}

    def test_upload_renames_and_indexes_once(self):
        upload = self.folder / 'download.pdf'
        make_pdf(upload)
        original = upload.read_bytes()
        result = u.process(self.root, lookup=self.lookup)
        self.assertEqual(len(result['added']), 1)
        self.assertFalse(result['pending'])
        renamed = self.folder / (TITLE + '.pdf')
        self.assertEqual(renamed.read_bytes(), original)
        index = (self.folder / 'zz-README.md').read_text()
        self.assertIn('**Open PDF**', index)
        self.assertIn('**Original source**', index)
        self.assertEqual(len(u.catalogued(self.root)), 1)
        self.assertEqual((self.root / 'bibliography.bib').read_text().count('@article'), 1)
        self.assertIn('**1 papers**', (self.root / 'README.md').read_text())
        before = self.snapshot()
        self.assertEqual(u.process(self.root, lookup=self.lookup)['added'], [])
        self.assertEqual(self.snapshot(), before)

    def test_crosslisting_reuses_existing_citation_without_network(self):
        make_pdf(self.folder / 'one.pdf')
        u.process(self.root, lookup=self.lookup)
        old = self.folder / (TITLE + '.pdf')
        other = self.root / 'phonon-hydrodynamics/references/theory/other.pdf'
        other.parent.mkdir(parents=True)
        other.write_bytes(old.read_bytes())
        result = u.process(self.root, lookup=lambda *_: self.fail('A duplicate should not need network metadata'))
        self.assertEqual(len(result['added']), 1)
        self.assertEqual((self.root / 'bibliography.bib').read_text().count('@article'), 1)
        self.assertIn('**1 papers**', (self.root / 'README.md').read_text())

    def test_cited_identifier_is_not_assumed_to_identify_upload(self):
        pdf = self.folder / 'unrelated.pdf'
        make_pdf(pdf, title='Different paper about another topic')
        result = u.process(self.root, lookup=self.lookup)
        self.assertEqual(result['added'], [])
        self.assertEqual(len(result['pending']), 1)
        self.assertTrue(pdf.exists())
        self.assertEqual((self.root / 'bibliography.bib').read_text(), '')

    def test_identifier_override_resolves_a_scan(self):
        pdf = self.folder / 'scan.pdf'
        make_pdf(pdf, title='', identifier='')
        self.assertEqual(len(u.process(self.root, lookup=self.lookup)['pending']), 1)
        result = u.process(self.root, pdf.relative_to(self.root).as_posix(), '10.9999/test.1', self.lookup)
        self.assertEqual(len(result['added']), 1)
        self.assertFalse(result['pending'])

    def test_filename_collision_preserves_both_uploads(self):
        make_pdf(self.folder / (TITLE + '.pdf'), title='Other identity', identifier='')
        make_pdf(self.folder / 'new.pdf')
        before = {p.name: p.read_bytes() for p in self.folder.glob('*.pdf')}
        result = u.process(self.root, lookup=self.lookup)
        self.assertEqual(result['added'], [])
        self.assertEqual({p.name: p.read_bytes() for p in self.folder.glob('*.pdf')}, before)
        self.assertEqual((self.root / 'bibliography.bib').read_text(), '')

    def test_valid_upload_is_not_blocked_by_unidentified_upload(self):
        make_pdf(self.folder / 'new.pdf')
        make_pdf(self.folder / 'unknown.pdf', title='', identifier='')
        result = u.process(self.root, lookup=self.lookup)
        self.assertEqual(len(result['added']), 1)
        self.assertEqual(len(result['pending']), 1)
        self.assertTrue((self.folder / 'unknown.pdf').exists())

    def test_same_folder_duplicate_is_flagged_without_deleting_it(self):
        make_pdf(self.folder / 'new.pdf')
        u.process(self.root, lookup=self.lookup)
        duplicate = self.folder / 'duplicate.pdf'
        duplicate.write_bytes((self.folder / (TITLE + '.pdf')).read_bytes())
        result = u.process(self.root, lookup=self.lookup)
        self.assertEqual(result['added'], [])
        self.assertIn('identical', result['pending'][0]['reason'])
        self.assertTrue(duplicate.exists())

    def test_existing_catalogue_prose_is_preserved(self):
        doc = self.folder / 'zz-README.md'
        approved = '# Electron hydrodynamics: theory\n\nExisting scope and approved descriptions.\n\n## Related background\n\n[All categories](../../../README.md)\n'
        doc.write_text(approved)
        make_pdf(self.folder / 'new.pdf')
        u.process(self.root, lookup=self.lookup)
        text = doc.read_text()
        self.assertIn(approved.split('[All categories]')[0].rstrip(), text)
        self.assertTrue(text.index('## Related background') < text.index('## Newly added'))
        self.assertTrue(text.index('## Newly added') < text.index('[All categories]'))

    def test_new_experiments_folder_updates_category_navigation(self):
        folder = self.root / 'electron-hydrodynamics/references/experiments'
        make_pdf(folder / 'new.pdf')
        u.process(self.root, lookup=self.lookup)
        self.assertIn('[Papers](electron-hydrodynamics/references/experiments/zz-README.md)', (self.root / 'README.md').read_text())

    def test_bibliography_deduplicates_identifier_case_and_arxiv_version(self):
        old = '@article{old,\n doi = {10.9999/TEST.1}\n}\n'
        self.assertEqual(u.add_bib(old, RECORD), old)
        old = '@misc{old,\n eprint = {2401.12345v1}\n}\n'
        record = dict(RECORD, arxiv='2401.12345v2')
        record.pop('doi')
        self.assertEqual(u.add_bib(old, record), old)

    def test_crossref_field_extraction(self):
        data = {'message': {'title': ['A &amp; B'], 'author': [{'family': 'Test', 'given': 'A.'}], 'published': {'date-parts': [[2024, 2, 3]]}, 'DOI': '10.9999/abc', 'container-title': ['Journal'], 'article-number': '012345'}}
        with patch.object(u, 'request', return_value=json.dumps(data).encode()):
            record = u.crossref('10.9999/abc')
        self.assertEqual(record['title'], 'A & B')
        self.assertEqual(record['year'], '2024')
        self.assertEqual(record['pages'], '012345')

    def test_arxiv_response_extraction(self):
        xml = b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Test Paper</title><published>2024-01-02T00:00:00Z</published><author><name>Alice Author</name></author></entry></feed>'
        with patch.object(u, 'request', return_value=xml):
            record = u.arxiv('2401.12345v2')
        self.assertEqual(record['year'], '2024')
        self.assertEqual(record['source'], 'https://arxiv.org/pdf/2401.12345v2')

    def test_invalid_pdf_never_creates_a_catalogue_entry(self):
        pdf = self.folder / 'broken.pdf'
        pdf.write_bytes(b'Not a PDF')
        result = u.process(self.root, lookup=self.lookup)
        self.assertEqual(result['added'], [])
        self.assertEqual(len(result['pending']), 1)
        self.assertTrue(pdf.exists())


if __name__ == '__main__':
    unittest.main()
