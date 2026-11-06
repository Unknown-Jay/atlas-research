"""v0.29.2 real Chromium smoke: text report preview, redaction, download.

Disposable SQLite case; mocked fetch bridge avoids public provider traffic.
No screenshots or platform-specific /mnt paths are needed.
"""
import asyncio
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]
TOKEN = 'atlas-structured-browser-test-token-123456789'


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def request(base, path, method='GET', payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {'Authorization': 'Bearer ' + TOKEN, 'Accept': 'application/json'}
    if data is not None:
        headers['Content-Type'] = 'application/json'
    with urlopen(Request(base + path, method=method, headers=headers, data=data), timeout=10) as response:
        return json.loads(response.read())


async def main():
    with tempfile.TemporaryDirectory() as tmp:
        port = free_port()
        env = {**os.environ, 'DATABASE_URL': f'sqlite:///{tmp}/report.db',
               'ATLAS_API_TOKEN': TOKEN, 'ATLAS_REQUIRE_TOKEN': '1',
               'ATLAS_AI_PROVIDER': 'off', 'OPENAI_API_KEY': '',
               'ATLAS_MONITORING_ENABLED': '0'}
        migration = subprocess.run([sys.executable, '-m', 'alembic', 'upgrade', 'head'],
                                   cwd=ROOT, env=env, capture_output=True, text=True, timeout=30)
        assert migration.returncode == 0, migration.stderr
        server = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'app.main:app',
                                   '--host', '127.0.0.1', '--port', str(port)],
                                  cwd=ROOT, env=env, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL)
        try:
            base = f'http://127.0.0.1:{port}'
            for _ in range(90):
                try:
                    with urlopen(base + '/api/health', timeout=.4) as response:
                        if response.status == 200:
                            break
                except Exception:
                    await asyncio.sleep(.12)
            else:
                raise AssertionError('Atlas report test server failed to start')
            created = request(base, '/api/projects', 'POST', {'title': 'Report browser smoke'})
            pid = created['id']
            saved = request(base, f'/api/projects/{pid}', 'PUT', {
                'title': 'Report browser smoke', 'version': created['version'],
                'nodes': [
                    {'id': 'a', 'type': 'Domain', 'label': 'Report Domain', 'x': -140, 'y': 0},
                    {'id': 'b', 'type': 'Organization', 'label': 'Test Registry', 'x': 140, 'y': 0},
                ],
                'edges': [
                    {'id': 'e1', 'source': 'a', 'target': 'b', 'label': 'associated with',
                     'url': 'https://source.example/record', 'citation': 'Public archive 2026',
                     'confidence': 'Unverified', 'observedAt': '2026-06-01'},
                ], 'history': []})
            assert saved['version'] == 2
            source = request(base, f'/api/projects/{pid}/sources', 'POST', {
                'title': 'Public registry reference', 'citation': 'Registry record',
                'url': 'https://sources.example/registry', 'entityIds': ['a'],
                'observedAt': '2026-05-31',
            })
            assert source['id']
            before = request(base, f'/api/projects/{pid}')
            async with async_playwright() as playwright:
                chromium = os.environ.get('ATLAS_TEST_CHROMIUM') or (
                    shutil.which('chromium') if sys.platform.startswith('linux') else None)
                launch = {'executable_path': chromium} if chromium else {}
                browser = await playwright.chromium.launch(headless=True,
                                                           args=['--no-sandbox'], **launch)
                try:
                    page = await browser.new_page(viewport={'width': 1440, 'height': 900},
                                                  accept_downloads=True)
                    page.set_default_timeout(10000)
                    errors, calls = [], []
                    page.on('pageerror', lambda err: errors.append(str(err)))

                    async def bridge(path, options):
                        calls.append(str(path))
                        def sync():
                            body = (options.get('body') or '').encode() or None
                            req = Request(base + path, method=options.get('method','GET'),
                                          headers=options.get('headers') or {}, data=body)
                            try:
                                with urlopen(req, timeout=10) as response:
                                    return {'status': response.status, 'payload': json.loads(response.read())}
                            except HTTPError as error:
                                return {'status': error.code, 'payload': json.loads(error.read())}
                        return await asyncio.to_thread(sync)

                    await page.expose_function('bridgeFetch', bridge)
                    script = """<script>window.fetch=async(path,opts={})=>{const r=await window.bridgeFetch(path,opts);return {ok:r.status<400,status:r.status,json:async()=>r.payload};};</script>"""
                    html = (ROOT / 'app/static/index.html').read_text().replace('<head>', '<head>' + script)
                    await page.set_content(html, wait_until='load')
                    await page.locator('#atlasTokenField').fill(TOKEN)
                    await page.locator('#atlasConnect').click()
                    await page.wait_for_function(
                        "document.querySelector('#syncState').textContent.includes('Saved to database')", timeout=15000)
                    assert await page.locator('#edgeCount').inner_text() == '1'
                    await page.locator('.atlas-menu-button').filter(has_text='Cases').click()
                    await page.get_by_role('menuitem', name='Generate report').click()
                    await page.get_by_text('Structured report builder').wait_for(timeout=12000)
                    assert await page.get_by_role('button', name='Download printable HTML report').count() == 1
                    generate = page.get_by_role('button', name='Generate report preview')
                    await generate.click()
                    await page.wait_for_function(
                        "document.querySelector('#atlasCaseStatus').textContent.includes('Report ready')", timeout=14000)
                    preview = page.get_by_role('textbox', name='Structured report preview')
                    text = await preview.input_value()
                    assert 'Atlas Investigation Report' in text and 'Relationship evidence register' in text
                    assert '[E0001]' in text and '[S0001]' in text
                    assert 'https://source.example/record' in text
                    assert request(base, f'/api/projects/{pid}') == before
                    await preview.fill(text + '\nReviewer comment added in editor.\n')
                    async with page.expect_download() as download_info:
                        await page.get_by_role('button', name='Download report').click()
                    dl = await download_info.value
                    assert dl.suggested_filename.endswith('.md')
                    assert 'Reviewer comment' in Path(await dl.path()).read_text()
                    # Changing options invalidates the previous report, preventing stale downloads.
                    selects = page.locator('.atlas-case-export-field select')
                    await selects.first.select_option('text')
                    assert await page.get_by_role('button', name='Download report').is_disabled()
                    await generate.click()
                    await page.wait_for_function(
                        "document.querySelector('#atlasCaseStatus').textContent.includes('Report ready')", timeout=14000)
                    assert 'RELATIONSHIP EVIDENCE REGISTER' in await preview.input_value()
                    # Redaction applies across structured exports, not just HTML.
                    await page.get_by_label('Remove dedicated source URL fields').check()
                    await selects.first.select_option('json')
                    await generate.click()
                    await page.wait_for_function(
                        "document.querySelector('#atlasCaseStatus').textContent.includes('Report ready')", timeout=14000)
                    parsed = json.loads(await preview.input_value())
                    assert parsed['schemaVersion'] == 'atlas-report/1'
                    assert parsed['urlFieldsRedacted'] is True
                    assert parsed['relationships'][0]['url'] == ''
                    assert parsed['sources'][0]['url'] == ''
                    assert await preview.get_attribute('readonly') is not None
                    async with page.expect_download() as json_download:
                        await page.get_by_role('button', name='Download report').click()
                    saved_file = await json_download.value
                    assert saved_file.suggested_filename.endswith('.json')
                    assert json.loads(Path(await saved_file.path()).read_text())['projectId'] == pid
                    assert request(base, f'/api/projects/{pid}') == before
                    assert not any('/assistant' in url for url in calls), calls
                    assert not errors, errors
                finally:
                    await browser.close()
        finally:
            server.terminate()
            try:
                server.wait(timeout=4)
            except subprocess.TimeoutExpired:
                server.kill(); server.wait(timeout=5)
    print('PASS: v0.29.2 Markdown/TXT/JSON, preview edits, revision guards, redaction, downloads, no graph changes')


if __name__ == '__main__':
    asyncio.run(main())
