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
EMAIL = 'mailto:hunter@huntersoftwareconsulting.com'
BOOKING = 'https://calendly.com/rhunterharris/20-minute-consultation'
SCORECARD = 'https://hunter-software-consulting.beehiiv.com/products/the-product-tech-scorecard'
TRACKING = 'utm_source=huntersoftwareconsulting.com&amp;utm_medium=services&amp;utm_campaign=ship-what-sells'
SERVICE_LINKS = f'''
<a href="{EMAIL}?subject=Ship%20What%20Sells%20from%20Services%20page">Email</a>
<a href="{BOOKING}?{TRACKING}">Book</a>
<a href="{SCORECARD}?{TRACKING}">Scorecard</a>
'''


def write_build(root, pages, home_content='', *, service_links=SERVICE_LINKS, service_cta=''):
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
        services_body = f'{service_cta}<div class="prose article-body">{service_links}</div>'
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
{services_body if route == SERVICES else ''}
{home_content if route == '/' else ''}
</main><footer><a href="{EMAIL}">Email</a></footer></body></html>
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
        for route in REQUIRED_PAGES:
            with self.subTest(route=route):
                public = self.temp / f'without-{REQUIRED_PAGES[route].lower()}'
                pages = {key: title for key, title in REQUIRED_PAGES.items() if key != route}
                write_build(public, pages)
                json_path = public / 'reports' / 'checks.json'
                report = self.check_site(
                    public, '--json', json_path,
                    errors=[f'{route.lstrip("/")}index.html: required route missing'],
                )
                self.assertEqual(json.loads(json_path.read_text(encoding='utf-8')), report)

    def test_homepage_cannot_be_a_redirect(self):
        write_build(self.public, {SERVICES: 'Services', ABOUT: 'About'})
        target = BASE_URL + SERVICES
        (self.public / 'index.html').write_text(
            f'<meta http-equiv="refresh" content="0; url={target}">'
            f'<link rel="canonical" href="{target}">',
            encoding='utf-8',
        )
        self.check_site(self.public, errors=['index.html: required homepage is a redirect'])

    def test_template_cta_cannot_satisfy_services_body_contacts(self):
        template_cta = (
            f'<div class="actions article-actions"><a href="{BOOKING}?{TRACKING}">Book</a>'
            f'<a href="{EMAIL}?subject=Ship%20What%20Sells">Email</a></div>'
        )
        body_links = SERVICE_LINKS.replace(EMAIL, EMAIL + '.example').replace(BOOKING, BOOKING + '-elsewhere')
        write_build(self.public, REQUIRED_PAGES, service_links=body_links, service_cta=template_cta)
        self.check_site(self.public, errors=['services: email route missing', 'services: booking route missing'])

    def test_services_contact_destinations_must_match(self):
        for expected, replacement, message in (
            (EMAIL, EMAIL + '.example', 'email route missing'),
            (BOOKING, BOOKING + '-elsewhere', 'booking route missing'),
            (BOOKING, 'https://calendly.com.example/rhunterharris/20-minute-consultation', 'booking route missing'),
            (SCORECARD, 'https://example.com/' + SCORECARD.removeprefix('https://'), 'existing scorecard route missing'),
            (SCORECARD, SCORECARD + '-elsewhere', 'existing scorecard route missing'),
        ):
            with self.subTest(replacement=replacement):
                links = SERVICE_LINKS.replace(expected, replacement)
                write_build(self.public, REQUIRED_PAGES, service_links=links)
                self.check_site(self.public, errors=[f'services: {message}'])

    def test_services_contact_query_keys_must_match(self):
        for query in ('to=other@example.com', 'cc=other@example.com', '%62cc=other@example.com'):
            with self.subTest(query=query):
                links = SERVICE_LINKS.replace('subject=Ship', f'{query}&amp;subject=Ship')
                write_build(self.public, REQUIRED_PAGES, service_links=links)
                self.check_site(self.public, errors=['services: email route missing'])

        links = SERVICE_LINKS.replace(f'{BOOKING}?', f'{BOOKING}?unexpected=&amp;')
        write_build(self.public, REQUIRED_PAGES, service_links=links)
        self.check_site(self.public, errors=['services: booking route missing'])

    def test_services_queries_are_optional(self):
        links = ''.join(f'<a href="{destination}">Contact</a>' for destination in (EMAIL, BOOKING, SCORECARD))
        write_build(self.public, REQUIRED_PAGES, service_links=links)
        self.check_site(self.public)

    def test_broken_internal_reference(self):
        write_build(self.public, REQUIRED_PAGES, '<a href="/missing/">Missing page</a>')
        self.check_site(self.public, errors=['index.html: broken internal reference /missing/'])

    def test_valueless_meta_content_reports_instead_of_crashing(self):
        write_build(self.public, REQUIRED_PAGES, '<a href="/missing/">Missing page</a>')
        page = self.public / 'index.html'
        text = page.read_text(encoding='utf-8')
        page.write_text(
            text.replace('<meta name="description" content="Home description">', '<meta name="description" content>'),
            encoding='utf-8',
        )
        json_path = self.temp / 'checks.json'
        report = self.check_site(self.public, '--json', json_path, errors=[
            'index.html: description missing or duplicated',
            'index.html: broken internal reference /missing/',
        ])
        self.assertEqual(json.loads(json_path.read_text(encoding='utf-8')), report)

    def test_missing_anchor_on_existing_page(self):
        write_build(self.public, REQUIRED_PAGES, f'<a href="{ABOUT}#missing">Missing heading</a>')
        self.check_site(self.public, errors=[f'index.html: missing fragment {ABOUT}#missing'])

    def test_alias_requires_same_origin_and_canonical_destination(self):
        write_build(self.public, REQUIRED_PAGES)
        alias = self.public / 'archived' / 'index.html'
        alias.parent.mkdir()
        for destination, error in (
            (BASE_URL + ABOUT, None),
            ('https://unrelated.example' + ABOUT, 'redirect target has wrong origin'),
            (BASE_URL.replace('https:', 'http:') + ABOUT, 'redirect target has wrong origin'),
            (BASE_URL + ABOUT + 'index.html', 'redirect target is not a canonical page'),
            (BASE_URL + '/share.svg', 'redirect target is not a canonical page'),
            (BASE_URL + '/archived/', 'redirect target is not a canonical page'),
        ):
            with self.subTest(destination=destination):
                alias.write_text(
                    f'<link rel="canonical" href="{destination}">'
                    f'<meta http-equiv="refresh" content="0; url={destination}">',
                    encoding='utf-8',
                )
                errors = [f'archived/index.html: {error}: {destination}'] if error else []
                self.check_site(self.public, errors=errors)

    def test_duplicate_sitemap_entry_names_url(self):
        write_build(self.public, REQUIRED_PAGES)
        sitemap = self.public / 'sitemap.xml'
        home_entry = f'<url><loc>{BASE_URL}/</loc></url>'
        sitemap.write_text(
            sitemap.read_text(encoding='utf-8').replace(home_entry, home_entry * 2),
            encoding='utf-8',
        )
        self.check_site(self.public, errors=[f'sitemap.xml: duplicate canonical entry: {BASE_URL}/'])

    def test_homepage_srcset_checks_each_local_variant(self):
        write_build(
            self.public, REQUIRED_PAGES,
            '<img src="/portrait-small.webp" alt="Portrait" '
            'srcset="/portrait-small.webp 480w, /portrait-large.webp 960w">',
        )
        (self.public / 'portrait-small.webp').touch()
        large = self.public / 'portrait-large.webp'
        large.touch()
        self.check_site(self.public)
        large.unlink()
        self.check_site(self.public, errors=['index.html: broken internal reference /portrait-large.webp'])

    def test_local_twitter_image_requires_output(self):
        write_build(self.public, REQUIRED_PAGES)
        page = self.public / 'index.html'
        text = page.read_text(encoding='utf-8')
        image = BASE_URL + '/twitter-card.webp'
        page.write_text(
            text.replace('name="twitter:image" content="/share.svg"', f'name="twitter:image" content="{image}"'),
            encoding='utf-8',
        )
        self.check_site(self.public, errors=[f'index.html: broken internal reference {image}'])
        (self.public / 'twitter-card.webp').touch()
        self.check_site(self.public)

    def test_linked_writing_feed_must_be_rss(self):
        write_build(self.public, REQUIRED_PAGES, '<a href="/posts/index.xml">Writing RSS</a>')
        feed = self.public / 'posts' / 'index.xml'
        feed.parent.mkdir()
        self.check_site(self.public, errors=['index.html: broken internal reference /posts/index.xml'])
        feed.write_text(
            f'<rss version="2.0"><channel><title>Writing</title><link>{BASE_URL}/posts/</link>'
            '<description>Latest articles</description></channel></rss>', encoding='utf-8',
        )
        self.check_site(self.public)
        feed.write_text('<feed/>', encoding='utf-8')
        self.check_site(self.public, errors=['posts/index.xml: expected an RSS 2.0 feed with a channel'])
        feed.write_text('<rss version="2.0"><channel>', encoding='utf-8')
        self.assertRegex(self.run_checker()[0], r'^posts/index\.xml: invalid RSS XML:')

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
