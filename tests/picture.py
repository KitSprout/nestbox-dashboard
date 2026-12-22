#!/usr/bin/env python3
"""Takes the picture in the READMEs, docs/page.png, of the page with the made-up computer of fake.py.

    uv run --with playwright python tests/picture.py [<browser>]

<browser> is a Chrome or Chromium; without it playwright's own is used.
"""
import os
import re
import subprocess
import sys
import tempfile

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
FAKE = os.path.join(HERE, 'fake.py')

with tempfile.TemporaryDirectory() as home, sync_playwright() as p:
    os.symlink(FAKE, os.path.join(home, 'nestbox'))
    subprocess.run([sys.executable, FAKE, 'transcripts', os.path.join(home, '.claude')], check=True)
    env = {**os.environ, 'HOME': home, 'PATH': home + os.pathsep + os.environ['PATH'], 'SSH_CONNECTION': 'no browser', 'NESTBOX_EXT_DATA': home}
    env.pop('CLAUDE_CONFIG_DIR', None)
    page_program = subprocess.Popen([sys.executable, os.path.join(HERE, '..', 'src', 'main.py'), 'open'], stdout=subprocess.PIPE, text=True, env=env)
    try:
        address = re.search(r'http://\S+', page_program.stdout.readline())[0]
        browser = p.chromium.launch(executable_path=sys.argv[1] if sys.argv[1:] else None)
        page = browser.new_page(viewport={'width': 1280, 'height': 860}, device_scale_factor=2, color_scheme='light')
        page.goto(address)
        page.wait_for_selector('#v-overview:not([hidden])')
        while page.locator('#need button', has_text='Hide').count():  # the notices take the whole first screen
            page.locator('#need button', has_text='Hide').first.click()
        page.wait_for_timeout(500)
        page.screenshot(path=os.path.join(HERE, '..', 'docs', 'page.png'))
        browser.close()
    finally:
        page_program.terminate()
