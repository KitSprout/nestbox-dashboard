"""Tests of the page that introduces the dashboard (site/build.py): it is built into a temporary folder."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
with open(os.path.join(ROOT, 'nestbox-extension.json')) as f:
    MANIFEST = json.load(f)


def build(root, out):
    return subprocess.run([sys.executable, '-B', os.path.join(root, 'site', 'build.py'), '--output', out],
                          capture_output=True, text=True)


class Site(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder)
        self.out = os.path.join(self.folder, 'site')

    def page(self, *parts):
        with open(os.path.join(self.out, *parts, 'index.html'), encoding='utf-8') as f:
            return f.read()

    def test_both_languages_show_what_the_manifest_declares(self):
        done = build(ROOT, self.out)
        self.assertEqual(done.returncode, 0, done.stderr)
        with open(os.path.join(ROOT, 'docs', 'commands.md'), encoding='utf-8') as f:
            lines = re.findall(r'^\$ (nestbox .*)$', f.read(), re.M)
        self.assertTrue(lines)
        for lang, other in (('', 'zh-TW/'), ('zh-TW', '../')):
            page = self.page(lang)
            self.assertNotRegex(page, r'\{[A-Za-z0-9_.-]+\}')
            self.assertIn(f' {MANIFEST["version"]} · ', page)
            self.assertIn(f'href="{other}" hreflang=', page)
            self.assertIn('<span>nestbox extensions add dashboard</span>', page)
            for c in MANIFEST['commands']:
                entry = re.search(rf'<article class="entry" id="dashboard-{c["name"]}">.*?</article>', page, re.S)[0]
                self.assertIn(f'<li><a href="#dashboard-{c["name"]}">', page)
                self.assertIn(f'<span class="kind">{c["kind"]}</span>', entry)
                self.assertEqual(re.findall(r'<dt>--([a-z-]+)', entry), [f['name'] for f in c['flags']])
            for line in lines:
                self.assertIn(f'<span>{line}</span>', page)
            for name in re.findall(r'(?:href|src)="(?:\.\./)?(assets/[^"]+)"', page):
                self.assertTrue(os.path.isfile(os.path.join(self.out, name)), name)
        for font in re.findall(r'url\((fonts/[^)]+)\)', open(os.path.join(self.out, 'assets', 'style.css')).read()):
            self.assertTrue(os.path.isfile(os.path.join(self.out, 'assets', font)), font)

    def test_an_option_without_words_stops_the_build(self):
        root = os.path.join(self.folder, 'copy')
        for name in ('site', 'docs', 'src'):
            shutil.copytree(os.path.join(ROOT, name), os.path.join(root, name), ignore=shutil.ignore_patterns('__pycache__'))
        manifest = json.loads(json.dumps(MANIFEST))
        manifest['commands'][0]['flags'].append({'name': 'quiet', 'brief': 'say nothing', 'type': 'switch'})
        with open(os.path.join(root, 'nestbox-extension.json'), 'w') as f:
            json.dump(manifest, f)
        done = build(root, self.out)
        self.assertEqual(done.returncode, 1)
        self.assertIn("build: KeyError('quiet')", done.stderr)
        self.assertFalse(os.path.exists(self.out))


if __name__ == '__main__':
    unittest.main()
