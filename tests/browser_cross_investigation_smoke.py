"""v0.29.5 browser smoke: explicit project compare and review without graph edits.

Disposable database, authenticated local API, browser fetch bridge; no provider calls.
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
TOKEN = 'atlas-cross-project-browser-smoke-token-123456789'


def port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def request(base, path, method='GET', payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {'Authorization': 'Bearer ' + TOKEN, 'Content-Type': 'application/json'}
    with urlopen(Request(base + path, data=data, headers=headers, method=method), timeout=10) as r:
        return json.loads(r.read())


async def main():
    with tempfile.TemporaryDirectory() as temp:
        chosen_port = port()
        env = {**os.environ, 'DATABASE_URL': f'sqlite:///{temp}/compare.db',
               'ATLAS_API_TOKEN': TOKEN, 'ATLAS_REQUIRE_TOKEN': '1',
               'ATLAS_MONITORING_ENABLED': '0', 'ATLAS_AI_PROVIDER': 'off',
               'OPENAI_API_KEY': ''}
        migrated = subprocess.run([sys.executable, '-m', 'alembic', 'upgrade', 'head'],
                                  cwd=ROOT, env=env, capture_output=True, text=True, timeout=40)
        assert migrated.returncode == 0, migrated.stderr
        server = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'app.main:app',
                                   '--host', '127.0.0.1', '--port', str(chosen_port)],
                                  cwd=ROOT, env=env, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL)
        try:
            base = f'http://127.0.0.1:{chosen_port}'
            for _ in range(100):
                try:
                    with urlopen(base + '/api/health', timeout=.3) as result:
                        if result.status == 200:
                            break
                except Exception:
                    await asyncio.sleep(.12)
            else:
                raise AssertionError('Test Atlas server did not start')
            source = request(base, '/api/projects', 'POST', {'title': 'Alpha investigation'})
            dest = request(base, '/api/projects', 'POST', {'title': 'Beta investigation'})
            a, b = source['id'], dest['id']
            request(base, f'/api/projects/{a}', 'PUT', {'version': 1, 'title': 'Alpha investigation',
                'nodes': [{'id': 'a-domain', 'type': 'Domain', 'label': 'Example.Org',
                           'citation': 'Alpha registration evidence'},
                          {'id': 'a-ip', 'type': 'IP Address', 'label': '8.8.8.8'},
                          {'id': 'a-handle', 'type': 'Username', 'label': 'shared_user'}],
                'edges': [{'id': 'a-dns', 'source': 'a-domain', 'target': 'a-ip',
                           'label': 'resolves to', 'citation': 'Alpha DNS capture'}], 'history': []})
            request(base, f'/api/projects/{b}', 'PUT', {'version': 1, 'title': 'Beta investigation',
                'nodes': [{'id': 'b-domain', 'type': 'Domain', 'label': 'example.org.'},
                          {'id': 'b-ip', 'type': 'IP Address', 'label': '8.8.8.8'},
                          {'id': 'b-handle', 'type': 'Username', 'label': 'shared_user'}],
                'edges': [], 'history': []})
            before = (request(base, f'/api/projects/{a}'), request(base, f'/api/projects/{b}'))
            async with async_playwright() as playwright:
                chromium = os.getenv('ATLAS_TEST_CHROMIUM') or (
                    shutil.which('chromium') if sys.platform.startswith('linux') else None)
                options = {'executable_path': chromium} if chromium else {}
                browser = await playwright.chromium.launch(headless=True,
                                                           args=['--no-sandbox'], **options)
                try:
                    page = await browser.new_page(viewport={'width': 1440, 'height': 900}, accept_downloads=True)
                    page.set_default_timeout(15000)
                    page_errors = []
                    page.on('pageerror', lambda err: page_errors.append(str(err)))

                    async def bridge(path, options):
                        def sync():
                            data = (options.get('body') or '').encode() or None
                            req = Request(base + path, method=options.get('method', 'GET'),
                                          headers=options.get('headers') or {}, data=data)
                            try:
                                with urlopen(req, timeout=10) as response:
                                    return {'status': response.status, 'payload': json.loads(response.read())}
                            except HTTPError as exc:
                                return {'status': exc.code, 'payload': json.loads(exc.read())}
                        return await asyncio.to_thread(sync)

                    await page.expose_function('bridgeFetch', bridge)
                    script = '<script>window.fetch=async(path,opts={})=>{const r=await window.bridgeFetch(path,opts);return {ok:r.status<400,status:r.status,json:async()=>r.payload};};</script>'
                    html = (ROOT / 'app/static/index.html').read_text().replace('<head>', '<head>' + script)
                    await page.set_content(html, wait_until='load')
                    await page.locator('#atlasTokenField').fill(TOKEN)
                    await page.locator('#atlasConnect').click()
                    await page.wait_for_function(
                        "document.querySelector('#syncState').textContent.includes('Saved to database')",
                        timeout=16000)
                    # Atlas opens the most-recent project; explicitly activate Alpha.
                    await page.get_by_role('button', name='Case', exact=True).click()
                    await page.get_by_role('menuitem', name='Change case…').click()
                    chooser = page.get_by_role('dialog', name='Change case')
                    await chooser.get_by_label('Available cases').select_option(a)
                    open_case = chooser.get_by_role('button', name='Open selected case')
                    if await open_case.is_enabled():
                        await open_case.click()
                    else:
                        await chooser.get_by_role('button', name='Cancel').click()
                    await chooser.wait_for(state='hidden')
                    await page.wait_for_function("document.querySelector('#projectTitle').textContent.includes('Alpha')")
                    await page.get_by_role('button', name='Case', exact=True).click()
                    await page.get_by_role('menuitem', name='Compare investigations').click()
                    panel = page.locator('#atlasCaseBody')
                    await panel.get_by_text('Cross-investigation identifier comparison').wait_for()
                    assert await panel.locator('.atlas-case-compare-match').count() == 0
                    await panel.get_by_label('Comparison investigation').select_option(b)
                    await panel.get_by_role('button', name='Compare saved investigations').click()
                    await panel.locator('.atlas-case-compare-match').first.wait_for()
                    assert await panel.locator('.atlas-case-compare-match').count() == 2
                    assert '2 shared indicators' in await panel.inner_text()
                    await panel.locator('.atlas-case-compare-match').first.locator('summary').click()
                    assert 'Alpha registration evidence' in await panel.inner_text()
                    assert 'Alpha DNS capture' in await panel.inner_text()
                    async with page.expect_download() as download_info:
                        await panel.get_by_role('button', name='Download comparison (.txt)').click()
                    download = await download_info.value
                    assert download.suggested_filename.endswith('.txt')
                    content = (await download.path()).read_text()
                    assert 'ATLAS CROSS-INVESTIGATION COMPARISON' in content
                    assert 'example.org' in content
                    await panel.get_by_text('Include exact username-text candidates').check()
                    assert await panel.locator('.atlas-case-compare-match').count() == 0
                    await panel.get_by_role('button', name='Compare saved investigations').click()
                    await page.wait_for_function("document.querySelectorAll('#atlasCaseBody .atlas-case-compare-match').length===3")
                    assert 'not proof' in await panel.inner_text()
                    assert not page_errors, page_errors
                    assert before == (request(base, f'/api/projects/{a}'),
                                      request(base, f'/api/projects/{b}'))
                    # Switching investigations occurs only on a deliberate action.
                    await panel.locator('.atlas-case-compare-match').first.locator('summary').click()
                    page.once('dialog', lambda dialog: asyncio.create_task(dialog.accept()))
                    await panel.get_by_role('button', name='Switch & inspect compared entity').first.click()
                    await page.wait_for_function("document.querySelector('#projectTitle').textContent.includes('Beta')")
                    assert await page.locator('#atlasCaseBody .atlas-case-compare-match').count() >= 1 or await page.locator('.atlas-case-overlay').is_hidden()
                    assert await page.locator('.atlas-case-overlay').is_hidden()
                    assert before == (request(base, f'/api/projects/{a}'),
                                      request(base, f'/api/projects/{b}'))
                finally:
                    await browser.close()
        finally:
            server.terminate()
            try:
                server.wait(timeout=7)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait(timeout=5)
    print('PASS: cross-investigation matching, opt-in handles, export, read-only saved graphs')


if __name__ == '__main__':
    asyncio.run(main())
