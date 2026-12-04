import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


CHECKER = Path(__file__).resolve().parents[1] / 'scripts' / 'check_site.py'
BASE_URL = 'https://huntersoftwareconsulting.com'
SERVICES = '/pages/services/'
ABOUT = '/pages/about-me/'
REQUIRED_PAGES = {'/': 'Home', SERVICES: 'Services', ABOUT: 'About'}
REVISION_DATE = '2025-01-02'
SERVICE_LINKS = '''
<a href="mailto:hunter@huntersoftwareconsulting.com">Email</a>
<a href="https://calendly.com/rhunterharris/20-minute-consultation">Book</a>
<a href="https://www.beehiiv.com/products/the-product-tech-scorecard">Scorecard</a>
'''


def write_build(root, pages, home_content=''):
    for route, title in pages.items():
        canonical = BASE_URL + route
        schema = {
            '@context': 'https://schema.org',
            '@graph': [
                {'@type': 'Organization', '@id': '#organization', 'founder': {'@id': '#founder'}},
                {'@type': 'Person', '@id': '#founder'},
                {'@type': 'WebPage', '@id': canonical, 'url': canonical, 'dateModified': REVISION_DATE},
            ],
        }
        path = root / route.strip('/') / 'index.html'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f'''<!doctype html>
<html lang="en"><head>
<title>{title}</title>
<link rel="canonical" href="{canonical}">
<meta name="description" content="{title} description">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{title} description">
<meta property="og:url" content="{canonical}">
<meta property="og:image" content="/share.svg">
<meta property="og:image:alt" content="Share image">
<meta name="twitter:title" content="{title}">
<meta name="twitter:description" content="{title} description">
<meta name="twitter:image" content="/share.svg">
<meta name="twitter:card" content="summary">
<script type="application/ld+json">{json.dumps(schema)}</script>
</head><body><main>
<h1 id="heading">{title}</h1>
<time datetime="{REVISION_DATE}">{REVISION_DATE}</time>
{SERVICE_LINKS if route == SERVICES else ''}
{home_content if route == '/' else ''}
</main></body></html>
''', encoding='utf-8')
    (root / 'share.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg"/>', encoding='utf-8')
    sitemap_entries = ''.join(f'<url><loc>{BASE_URL}{route}</loc></url>' for route in pages)
    (root / 'sitemap.xml').write_text(
        f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{sitemap_entries}</urlset>',
        encoding='utf-8',
    )
    (root / 'robots.txt').write_text(
        f'User-agent: *\nAllow: /\nSitemap: {BASE_URL}/sitemap.xml\n', encoding='utf-8',
    )


class CheckSiteCLITest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.temp = Path(directory.name)
        self.public = self.temp / 'public'

    def check_site(self, public, *args, errors=()):
        process = subprocess.run(
            [sys.executable, str(CHECKER), str(public), *map(str, args)],
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(process.returncode, 1 if errors else 0, process.stdout + process.stderr)
        self.assertEqual(process.stderr, '')
        report = json.loads(process.stdout)
        self.assertEqual(report['passed'], not errors)
        self.assertEqual(report['errors'], list(errors))
        return report

    def test_valid_build(self):
        write_build(self.public, REQUIRED_PAGES, f'<a href="{ABOUT}#heading">About</a>')
        report = self.check_site(self.public)
        self.assertEqual(report['html_files'], len(REQUIRED_PAGES))

    def test_missing_required_route(self):
        for route in (SERVICES, ABOUT):
            with self.subTest(route=route):
                public = self.temp / route.strip('/')
                pages = {key: title for key, title in REQUIRED_PAGES.items() if key != route}
                write_build(public, pages)
                json_path = public / 'reports' / 'checks.json'
                report = self.check_site(
                    public, '--json', json_path,
                    errors=[f'{route.lstrip("/")}index.html: required route missing'],
                )
                self.assertEqual(json.loads(json_path.read_text(encoding='utf-8')), report)

    def test_broken_internal_reference(self):
        write_build(self.public, REQUIRED_PAGES, '<a href="/missing/">Missing page</a>')
        self.check_site(self.public, errors=['index.html: broken internal reference /missing/'])

    def test_missing_anchor_on_existing_page(self):
        write_build(self.public, REQUIRED_PAGES, f'<a href="{ABOUT}#missing">Missing heading</a>')
        self.check_site(self.public, errors=[f'index.html: missing fragment {ABOUT}#missing'])

    def test_baseline_route_retention(self):
        baseline = self.temp / 'baseline'
        previous_pages = {**REQUIRED_PAGES, '/archived/': 'Archived page'}
        write_build(baseline, previous_pages)
        write_build(self.public, REQUIRED_PAGES)
        report = self.check_site(
            self.public, '--baseline', baseline,
            errors=['archived/index.html: previous HTML route removed'],
        )
        self.assertEqual(report['baseline_routes_checked'], len(previous_pages))

        write_build(self.public, previous_pages)
        self.check_site(self.public, '--baseline', baseline)

    def run_checker(self):
        process = subprocess.run(
            [sys.executable, str(CHECKER), str(self.public)],
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(process.returncode, 1)
        self.assertEqual(process.stderr, '')
        return json.loads(process.stdout)['errors']

    def test_malformed_structured_data_reports_instead_of_crashing(self):
        for bad in ('[]', '{"@graph": "x"}', '{"@graph": [1]}'):
            with self.subTest(schema=bad):
                write_build(self.public, REQUIRED_PAGES)
                for route in (SERVICES, ABOUT):
                    page = self.public / route.strip('/') / 'index.html'
                    text = page.read_text(encoding='utf-8')
                    start = text.index('>', text.index('application/ld+json')) + 1
                    page.write_text(text[:start] + bad + text[text.index('</script>'):], encoding='utf-8')
                errors = self.run_checker()
                for route in (SERVICES, ABOUT):
                    self.assertIn(f'{route.strip("/")}/index.html: missing visible revision date', errors)

    def test_malformed_sitemap_reports_instead_of_crashing(self):
        write_build(self.public, REQUIRED_PAGES)
        (self.public / 'sitemap.xml').write_text('<urlset', encoding='utf-8')
        errors = self.run_checker()
        self.assertEqual(len(errors), 1)
        self.assertTrue(errors[0].startswith('sitemap.xml: invalid XML'), errors)

    def test_null_blogposting_headline_reports_instead_of_crashing(self):
        write_build(self.public, REQUIRED_PAGES, '<a href="/missing/">Missing page</a>')
        page = self.public / 'index.html'
        text = page.read_text(encoding='utf-8')
        start = text.index('>', text.index('application/ld+json')) + 1
        end = text.index('</script>')
        schema = json.loads(text[start:end])
        schema['@graph'].append({
            '@type': 'BlogPosting', '@id': '#post', 'headline': None,
            'author': {'@id': '#founder'}, 'publisher': {'@id': '#organization'},
            'datePublished': REVISION_DATE,
        })
        page.write_text(text[:start] + json.dumps(schema) + text[end:], encoding='utf-8')
        errors = self.run_checker()
        self.assertEqual(len(errors), 2, errors)
        self.assertIn('index.html: broken internal reference /missing/', errors)
        self.assertTrue(any(e.startswith('index.html: invalid structured data contract') for e in errors), errors)

    def test_unknown_sitemap_encoding_reports_instead_of_crashing(self):
        write_build(self.public, REQUIRED_PAGES, '<a href="/missing/">Missing page</a>')
        (self.public / 'sitemap.xml').write_text(
            '<?xml version="1.0" encoding="no-such-encoding"?><urlset/>', encoding='utf-8',
        )
        errors = self.run_checker()
        self.assertEqual(len(errors), 2, errors)
        self.assertIn('index.html: broken internal reference /missing/', errors)
        self.assertTrue(any(e.startswith('sitemap.xml: invalid XML') for e in errors), errors)
