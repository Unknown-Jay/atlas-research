"""Atlas v0.28.3: right-click contextual transforms, review, approval and project isolation.

Disposable authenticated SQLite; mocked provider responses; no network lookup API keys
or external source requests. Compatible with macOS managed and CI Linux Chromium.
Run: python3 tests/browser_contextual_transforms_smoke.py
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
TOKEN = 'atlas-context-browser-token-12345678901234'


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def request(base, path, method='GET', payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {'Authorization': 'Bearer ' + TOKEN, 'Accept': 'application/json'}
    if data is not None:
        headers['Content-Type'] = 'application/json'
    req = Request(base + path, method=method, data=data, headers=headers)
    with urlopen(req, timeout=10) as response:
        return json.loads(response.read())


def seed(base, title, nodes):
    created = request(base, '/api/projects', 'POST', {'title': title})
    request(base, '/api/projects/' + created['id'], 'PUT', {
        'title': title, 'version': created['version'], 'isDemo': False,
        'nodes': nodes, 'edges': [], 'history': []})
    return created['id']


async def main():
    with tempfile.TemporaryDirectory() as folder:
        port = free_port()
        env = {**os.environ,
               'DATABASE_URL': f'sqlite:///{folder}/atlas.db',
               'ATLAS_API_TOKEN': TOKEN, 'ATLAS_REQUIRE_TOKEN': '1',
               'ATLAS_MONITORING_ENABLED': '0',
               'ATLAS_OTX_API_KEY': 'test-only-not-a-real-key',
               'ATLAS_ABUSEIPDB_API_KEY': 'test-only-not-a-real-key'}
        migrated = subprocess.run([sys.executable, '-m', 'alembic', 'upgrade', 'head'],
                                  cwd=ROOT, env=env, capture_output=True, text=True)
        assert migrated.returncode == 0, migrated.stderr
        server = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'app.main:app',
                                   '--host', '127.0.0.1', '--port', str(port)],
                                  cwd=ROOT, env=env,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            base = f'http://127.0.0.1:{port}'
            for _ in range(100):
                try:
                    with urlopen(base + '/api/health', timeout=.3) as response:
                        if response.status == 200:
                            break
                except Exception:
                    await asyncio.sleep(.12)
            else:
                raise AssertionError('Disposable Atlas backend failed to start')
            domain_id = seed(base, 'Context domain case', [
                {'id': 'd1', 'type': 'Domain', 'label': 'example.org', 'x': 0, 'y': 0},
            ])
            mixed_id = seed(base, 'Context mixed case', [
                {'id': 'u1', 'type': 'Username', 'label': 'TestUser', 'x': -200, 'y': 0},
                {'id': 'ip1', 'type': 'IP Address', 'label': '8.8.8.8', 'x': 100, 'y': 0},
                {'id': 'doc1', 'type': 'Document', 'label': 'Research memo', 'x': 220, 'y': 180},
            ])
            async with async_playwright() as pw:
                chromium = os.environ.get('ATLAS_TEST_CHROMIUM') or (
                    shutil.which('chromium') if sys.platform.startswith('linux') else None)
                kwargs = {'executable_path': chromium} if chromium else {}
                browser = await pw.chromium.launch(headless=True,
                                                   args=['--no-sandbox'], **kwargs)
                try:
                    page = await browser.new_page(viewport={'width': 1450, 'height': 900})
                    page.set_default_timeout(6000)
                    errors = []
                    calls = []
                    page.on('pageerror', lambda error: errors.append(str(error)))
                    rdap = {'provider': 'RDAP', 'status': 'found', 'subject': 'example.org',
                            'metadata': {'registeredAt': '2024-01-01'},
                            'notice': 'Registry evidence only; not attribution.',
                            'findings': [{'type': 'Organization', 'label': 'Example Registrar',
                                          'relation': 'registry registrar candidate',
                                          'citation': 'RDAP public metadata',
                                          'sourceUrl': 'https://example.org/rdap/evidence',
                                          'notes': 'Public registry data; review the original source.',
                                          'confidence': 'Unverified'}]}
                    profiles = {'provider': 'Atlas Public Username Discovery',
                                'status': 'found', 'subject': 'TestUser',
                                'metadata': {'providerChecks': [
                                    {'provider': 'github', 'status': 'found'}],
                                    'unverifiedLinks': []},
                                'notice': 'Matching handles do not establish identity.',
                                'findings': [{'type': 'Website',
                                              'label': 'https://github.com/TestUser',
                                              'relation': 'candidate public github account',
                                              'citation': 'Public GitHub profile API',
                                              'sourceUrl': 'https://github.com/TestUser',
                                              'notes': 'Test account candidate; no verified operator.',
                                              'confidence': 'Unverified'}]}

                    async def bridge_fetch(path, options):
                        calls.append(path)
                        if path == '/api/transforms/infrastructure':
                            payload = json.loads(options.get('body') or '{}')
                            assert payload == {'provider': 'rdap', 'value': 'example.org'}
                            return {'status': 200, 'payload': rdap}
                        if path == '/api/transforms/username-discovery':
                            payload = json.loads(options.get('body') or '{}')
                            assert payload == {'username': 'TestUser'}
                            return {'status': 200, 'payload': profiles}

                        def transport():
                            body = options.get('body')
                            headers = options.get('headers') or {}
                            req = Request(base + path, method=options.get('method', 'GET'),
                                          data=body.encode() if body else None, headers=headers)
                            try:
                                with urlopen(req, timeout=12) as result:
                                    return {'status': result.status,
                                            'payload': json.loads(result.read())}
                            except HTTPError as exc:
                                return {'status': exc.code,
                                        'payload': json.loads(exc.read())}
                        return await asyncio.to_thread(transport)

                    await page.expose_function('atlasBridgeFetch', bridge_fetch)
                    bridge = """<script>window.fetch=async (path,opts={})=>{
                      const r=await window.atlasBridgeFetch(path,opts);
                      return {status:r.status,ok:r.status<400,json:async()=>r.payload};};</script>"""
                    html = (ROOT / 'app/static/index.html').read_text().replace(
                        '<head>', '<head>' + bridge)
                    await page.set_content(html, wait_until='load')
                    await page.locator('#atlasTokenField').fill(TOKEN)
                    await page.locator('#atlasConnect').click()
                    await page.wait_for_function(
                        "document.querySelector('#syncState').textContent.includes('Saved to database')",
                        timeout=12000)
                    await page.get_by_role('button', name='Case', exact=True).click()
                    await page.get_by_role('menuitem', name='Change case…').click()
                    chooser = page.get_by_role('dialog', name='Change case')
                    await chooser.get_by_label('Available cases').select_option(domain_id)
                    open_case = chooser.get_by_role('button', name='Open selected case')
                    if await open_case.is_enabled():
                        await open_case.click()
                    else:
                        await chooser.get_by_role('button', name='Cancel').click()
                    await chooser.wait_for(state='hidden')
                    await page.wait_for_function(
                        "document.querySelector('#projectTitle').textContent==='Context domain case'",
                        timeout=10000)
                    # Right-click an actual centered graph node. Merely opening the menu
                    # must not invoke a provider API or mutate the graph.
                    rect = await page.locator('#graph').bounding_box()
                    await page.mouse.click(rect['x'] + rect['width']/2,
                                           rect['y'] + rect['height']/2, button='right')
                    menu = page.locator('#atlasContextTransforms')
                    await menu.wait_for(state='visible')
                    assert 'example.org' in await menu.inner_text()
                    assert 'RDAP registration' in await menu.inner_text()
                    assert 'OTX threat mentions' in await menu.inner_text()
                    assert '/api/transforms/infrastructure' not in calls
                    assert await page.locator('#edgeCount').inner_text() == '0'
                    # Keyed lookups open the existing consent/credential form.
                    await menu.get_by_role('menuitem', name='OTX threat mentions').click()
                    await page.locator('#atlasSourceForm').wait_for(state='visible')
                    assert await page.locator('#atlasSourceProvider').input_value() == 'otx'
                    assert '/api/transforms/infrastructure' not in calls
                    await page.locator('#atlasSourceCancel').click()
                    # Inspector button offers the same actions and supports keyboard.
                    await page.get_by_role('button', name='Run entity transforms').click()
                    await menu.wait_for(state='visible')
                    # Nested inspector/sidebar scroll must not remove menu buttons
                    # while Chromium scrolls the target into the visible area.
                    await page.evaluate("document.querySelector('.atlas-sidebar-scroll').dispatchEvent(new Event('scroll'))")
                    assert await menu.is_visible(), 'Nested scroll unexpectedly dismissed the transform menu'
                    await menu.get_by_role('menuitem', name='RDAP registration').click()
                    await page.locator('.transformitem').first.wait_for(timeout=10000)
                    text = await page.locator('#transformBody').inner_text()
                    assert 'Unverified' in text
                    assert 'Public registry data' in text
                    assert await page.locator('.atlas-transform-evidence-link').count() == 1
                    assert await page.locator('#edgeCount').inner_text() == '0'
                    # Change investigation while provider findings are unapproved:
                    # review panel must close; there must be no import to the new case.
                    await page.get_by_role('button', name='Case', exact=True).click()
                    await page.get_by_role('menuitem', name='Change case…').click()
                    chooser = page.get_by_role('dialog', name='Change case')
                    await chooser.get_by_label('Available cases').select_option(mixed_id)
                    open_case = chooser.get_by_role('button', name='Open selected case')
                    if await open_case.is_enabled():
                        await open_case.click()
                    else:
                        await chooser.get_by_role('button', name='Cancel').click()
                    await chooser.wait_for(state='hidden')
                    await page.wait_for_function(
                        "document.querySelector('#projectTitle').textContent==='Context mixed case'",
                        timeout=10000)
                    assert not await page.locator('#transformBack').evaluate(
                        '(el)=>el.classList.contains("open")')
                    assert await page.locator('#edgeCount').inner_text() == '0'
                    # Specific eligible actions by entity type.
                    await page.locator('.entitybutton').filter(has_text='8.8.8.8').click()
                    await page.get_by_role('button', name='Run entity transforms').click()
                    assert 'AbuseIPDB reputation' in await menu.inner_text()
                    assert 'RDAP registration' not in await menu.inner_text()
                    await menu.get_by_role('menuitem', name='AbuseIPDB reputation').click()
                    await page.locator('#atlasSourceForm').wait_for(state='visible')
                    assert await page.locator('#atlasSourceProvider').input_value() == 'abuseipdb'
                    await page.locator('#atlasSourceCancel').click()
                    await page.locator('.entitybutton').filter(has_text='Research memo').click()
                    await page.get_by_role('button', name='Run entity transforms').click()
                    assert 'No compatible public transforms' in await menu.inner_text()
                    await page.keyboard.press('Escape')
                    await page.locator('.entitybutton').filter(has_text='TestUser').click()
                    await page.get_by_role('button', name='Run entity transforms').click()
                    assert 'GitHub public profile' in await menu.inner_text()
                    await menu.get_by_role('menuitem', name='Public username discovery').click()
                    await page.locator('.transformitem').first.wait_for(timeout=10000)
                    assert await page.locator('#edgeCount').inner_text() == '0'
                    await page.locator('#commitTransform').click()
                    await page.wait_for_function(
                        "document.querySelector('#edgeCount').textContent==='1'",
                        timeout=10000)
                    await page.wait_for_function(
                        "document.querySelector('#syncState').textContent.includes('Saved to database')",
                        timeout=10000)
                    assert len(request(base, '/api/projects/'+mixed_id)['edges']) == 1
                    assert request(base, '/api/projects/'+domain_id)['edges'] == []
                    assert not errors, errors
                finally:
                    await browser.close()
        finally:
            server.terminate()
            try:
                server.wait(timeout=4)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()
    print('PASS: contextual menu by node type, no automatic requests/imports, evidence, project isolation and approved persistence')


if __name__ == '__main__':
    asyncio.run(main())
