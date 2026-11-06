"""v0.29.4 Chromium smoke: distinct evidence clocks and saved-state transitions.

Disposable SQLite + local test server. No provider calls, credentials, or /mnt paths.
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
TOKEN = 'atlas-historical-browser-smoke-token-123456789'


def port():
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
        server_port = port()
        env = {**os.environ, 'DATABASE_URL': f'sqlite:///{tmp}/historical.db',
               'ATLAS_API_TOKEN': TOKEN, 'ATLAS_REQUIRE_TOKEN': '1',
               'ATLAS_MONITORING_ENABLED': '0', 'ATLAS_AI_PROVIDER': 'off',
               'OPENAI_API_KEY': ''}
        migration = subprocess.run([sys.executable, '-m', 'alembic', 'upgrade', 'head'],
                                   cwd=ROOT, env=env, capture_output=True, text=True, timeout=40)
        assert migration.returncode == 0, migration.stderr
        server = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'app.main:app',
                                   '--host', '127.0.0.1', '--port', str(server_port)],
                                  cwd=ROOT, env=env, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL)
        try:
            base = f'http://127.0.0.1:{server_port}'
            for _ in range(95):
                try:
                    with urlopen(base + '/api/health', timeout=.3) as response:
                        if response.status == 200:
                            break
                except Exception:
                    await asyncio.sleep(.12)
            else:
                raise AssertionError('Test Atlas server did not start')
            created = request(base, '/api/projects', 'POST', {'title': 'Historical browser smoke'})
            pid = created['id']
            initial = {
                'title': 'Historical browser smoke', 'version': 1,
                'nodes': [{'id': 'domain', 'type': 'Domain', 'label': 'history.example'},
                          {'id': 'ip', 'type': 'IP Address', 'label': '8.8.8.8'}],
                'edges': [{'id': 'dns', 'source': 'domain', 'target': 'ip',
                           'label': 'resolves to', 'observedAt': '2026-05-03',
                           'citation': 'DNS evidence'}], 'history': []}
            assert request(base, f'/api/projects/{pid}', 'PUT', initial)['version'] == 2
            request(base, f'/api/projects/{pid}/snapshots', 'POST',
                    {'name': 'Earlier graph', 'projectVersion': 2})
            updated = request(base, f'/api/projects/{pid}')
            updated['nodes'].append({'id': 'ip2', 'type': 'IP Address', 'label': '9.9.9.9'})
            updated['edges'].append({'id': 'dns2', 'source': 'domain', 'target': 'ip2',
                                     'label': 'resolves to', 'observedAt': '2026-05-04',
                                     'citation': 'Second source'})
            assert request(base, f'/api/projects/{pid}', 'PUT', updated)['version'] == 3
            request(base, f'/api/projects/{pid}/sources', 'POST',
                    {'title': 'Historical public source', 'observedAt': '2026-05-02',
                     'citation': 'Archive', 'entityIds': ['domain']})
            saved_graph = request(base, f'/api/projects/{pid}')
            async with async_playwright() as playwright:
                chromium = os.getenv('ATLAS_TEST_CHROMIUM') or (
                    shutil.which('chromium') if sys.platform.startswith('linux') else None)
                options = {'executable_path': chromium} if chromium else {}
                browser = await playwright.chromium.launch(headless=True,
                                                           args=['--no-sandbox'], **options)
                try:
                    page = await browser.new_page(viewport={'width': 1440, 'height': 900})
                    page.set_default_timeout(13000)
                    errors = []
                    page.on('pageerror', lambda err: errors.append(str(err)))
                    async def bridge(path, options):
                        def sync():
                            data = (options.get('body') or '').encode() or None
                            req = Request(base + path, method=options.get('method', 'GET'),
                                          headers=options.get('headers') or {}, data=data)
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
                    assert 'Historical browser smoke' in await page.locator('#projectTitle').inner_text()
                    await page.locator('.atlas-menu-button').filter(has_text='Spacetime').click()
                    await page.get_by_role('menuitem', name='Historical intelligence').click()
                    panel = page.locator('#atlasStBody')
                    await panel.get_by_text('Evidence chronology').wait_for()
                    assert 'Event: 2026-05-02' in await panel.inner_text()
                    assert 'Recorded: 20' in await panel.inner_text()
                    assert 'Event: 2026-05-03 · Recorded: Unknown' in await panel.inner_text()
                    await panel.get_by_label('Chronology time axis').select_option('recordedAt')
                    await panel.get_by_label('Search historical evidence').fill('Historical public source')
                    assert await panel.locator('.atlas-st-history-row').count() == 1
                    await panel.get_by_label('Search historical evidence').fill('')
                    interval = panel.locator('.atlas-st-history-interval')
                    assert await interval.count() == 1
                    await interval.locator('summary').first.click()
                    assert '2 changes' in await interval.inner_text()
                    await interval.locator('.atlas-st-history-change summary').first.click()
                    assert '9.9.9.9' in await interval.inner_text()
                    assert request(base, f'/api/projects/{pid}') == saved_graph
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
    print('PASS: historical evidence clocks, saved-state change review, read-only graph')


if __name__ == '__main__':
    asyncio.run(main())
