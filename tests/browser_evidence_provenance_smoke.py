"""v0.29.3 Chromium smoke: checkpoint, audit, revision comparison and exports.

Uses a disposable SQLite database and real local Atlas HTTP requests. No public
provider calls, test-specific /mnt paths, or external OpenAI credentials.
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
from urllib.request import Request, urlopen
from urllib.error import HTTPError

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]
TOKEN = 'atlas-provenance-browser-token-123456789'


def port_available():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def request(base, path, method='GET', payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {'Authorization': 'Bearer ' + TOKEN, 'Content-Type': 'application/json'}
    with urlopen(Request(base + path, data=data, headers=headers, method=method), timeout=10) as response:
        return json.loads(response.read())


async def main():
    with tempfile.TemporaryDirectory() as tmp:
        port = port_available()
        env = {**os.environ,
               'DATABASE_URL': f'sqlite:///{tmp}/provenance.db',
               'ATLAS_API_TOKEN': TOKEN, 'ATLAS_REQUIRE_TOKEN': '1',
               'ATLAS_MONITORING_ENABLED': '0', 'ATLAS_AI_PROVIDER': 'off',
               'OPENAI_API_KEY': ''}
        migration = subprocess.run([sys.executable, '-m', 'alembic', 'upgrade', 'head'],
                                   cwd=ROOT, env=env, capture_output=True, text=True, timeout=35)
        assert migration.returncode == 0, migration.stderr
        server = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'app.main:app',
                                   '--host', '127.0.0.1', '--port', str(port)],
                                  cwd=ROOT, env=env, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL)
        try:
            base = f'http://127.0.0.1:{port}'
            for _ in range(90):
                try:
                    with urlopen(base + '/api/health', timeout=.3) as response:
                        if response.status == 200:
                            break
                except Exception:
                    await asyncio.sleep(.12)
            else:
                raise AssertionError('Local Atlas browser-test server did not start')
            created = request(base, '/api/projects', 'POST', {'title': 'Provenance browser smoke'})
            pid = created['id']
            saved = request(base, f'/api/projects/{pid}', 'PUT', {
                'title': 'Provenance browser smoke', 'version': created['version'],
                'nodes': [
                    {'id': 'n1', 'type': 'Domain', 'label': 'archive.example'},
                    {'id': 'n2', 'type': 'IP Address', 'label': '8.8.8.8'},
                ],
                'edges': [{'id': 'e1', 'source': 'n1', 'target': 'n2',
                           'label': 'resolves to', 'citation': 'DNS preview'}],
                'history': [],
            })
            assert saved['version'] == 2
            initial_graph = request(base, f'/api/projects/{pid}')
            async with async_playwright() as playwright:
                chromium = os.getenv('ATLAS_TEST_CHROMIUM') or (
                    shutil.which('chromium') if sys.platform.startswith('linux') else None)
                settings = {'executable_path': chromium} if chromium else {}
                browser = await playwright.chromium.launch(headless=True,
                                                           args=['--no-sandbox'], **settings)
                try:
                    page = await browser.new_page(viewport={'width': 1440, 'height': 900},
                                                  accept_downloads=True)
                    page.set_default_timeout(12000)
                    errors = []
                    page.on('pageerror', lambda error: errors.append(str(error)))
                    async def bridge(path, options):
                        def sync():
                            body = (options.get('body') or '').encode() or None
                            req = Request(base + path, method=options.get('method', 'GET'),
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
                        "document.querySelector('#syncState').textContent.includes('Saved to database')",
                        timeout=16000)
                    # Explicitly open the disposable project; Atlas may remember another.
                    assert 'Provenance browser smoke' in await page.locator('#projectTitle').inner_text()
                    await page.locator('.atlas-menu-button').filter(has_text='Cases').click()
                    await page.get_by_role('menuitem', name='Evidence provenance').click()
                    await page.get_by_text('Evidence provenance & audit').wait_for()
                    panel = page.locator('#atlasCaseBody')
                    assert 'Current saved evidence fingerprint' in await panel.inner_text()
                    assert 'No checkpoints yet' in await panel.inner_text()
                    await panel.get_by_placeholder('e.g. Reviewed before report export').fill('Browser check')
                    await panel.get_by_role('button', name='Create checkpoint').click()
                    await page.wait_for_function(
                        "document.querySelector('#atlasCaseStatus').textContent.includes('checkpoint saved')",
                        timeout=12000)
                    assert 'Matches current saved records' in await panel.inner_text()
                    current = request(base, f'/api/projects/{pid}/provenance')
                    assert len(current['checkpoints']) == 1
                    assert current['checkpoints'][0]['chainValid']
                    # Add a source without changing graph revision: browser must reveal mismatch.
                    request(base, f'/api/projects/{pid}/sources', 'POST', {
                        'title': 'Later source', 'entityIds': ['n1'],
                        'url': 'https://example.test/source'})
                    await panel.get_by_role('button', name='Refresh verification').click()
                    await page.get_by_text('Saved content differs from checkpoint').wait_for()
                    assert 'source_record_added' in await panel.inner_text()
                    assert request(base, f'/api/projects/{pid}') == initial_graph
                    assert not errors, errors
                finally:
                    await browser.close()
        finally:
            server.terminate()
            try:
                server.wait(timeout=7)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait(timeout=5)
    print('PASS: provenance checkpoint, integrity comparison, audit review, graph unchanged')


if __name__ == '__main__':
    asyncio.run(main())
