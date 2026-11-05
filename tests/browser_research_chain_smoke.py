"""v0.28.4 browser smoke: contextual domain chain, dependencies, and saved graph.

No external lookups, no private investigations. Runs with disposable SQLite and
mocked public-provider results. Uses Playwright-managed Chromium on macOS.
"""
import asyncio
import os
from pathlib import Path
import shutil
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient
from playwright.async_api import async_playwright
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import workflows
from app.database import Base, get_db
from app.main import app

ROOT = Path(__file__).resolve().parents[1]
TOKEN = 'atlas-browser-chain-token-123456789012345'


async def main():
    previous_token, previous_require = os.getenv('ATLAS_API_TOKEN'), os.getenv('ATLAS_REQUIRE_TOKEN')
    os.environ['ATLAS_API_TOKEN'] = TOKEN
    os.environ['ATLAS_REQUIRE_TOKEN'] = '1'
    old_step = workflows.execute_step
    with tempfile.TemporaryDirectory() as folder:
        engine = create_engine(f'sqlite:///{folder}/browser.db', connect_args={'check_same_thread': False})
        Base.metadata.create_all(engine)
        factory = sessionmaker(bind=engine, expire_on_commit=False)

        def override():
            with factory() as session:
                yield session

        app.dependency_overrides[get_db] = override
        workflows.PROVIDER_TIMES.clear()

        async def fake(step, label):
            await asyncio.sleep(.03)
            record = {'type': 'Dataset', 'label': 'AS15169',
                      'relation': 'observed announcing ASN',
                      'sourceUrl': 'https://stat.ripe.net/AS15169',
                      'citation': 'Simulated RIPEstat record',
                      'confidence': 'Documented',
                      'notes': 'Mock routing data; not actor attribution.'}
            if step == 'dns_a':
                return {'provider': 'Public DNS', 'findings': [{
                    'type': 'IP Address', 'label': '8.8.8.8',
                    'relation': 'public DNS A record (observed)',
                    'sourceUrl': 'https://dns.google/resolve?name=example.org&type=A',
                    'citation': 'Simulated public DNS', 'confidence': 'Documented',
                    'notes': 'Mock record; not proof of common control.'}]}
            if step == 'dns_aaaa':
                return {'provider': 'Public DNS', 'findings': []}
            if step == 'ip_routing':
                return {'provider': 'RIPEstat', 'findings': [record]}
            if step == 'ip_otx':
                return {'provider': 'OTX', 'findings': [{
                    'type': 'Dataset', 'label': 'OTX pulse: Example',
                    'relation': 'indicator mentioned in OTX pulse (candidate)',
                    'sourceUrl': 'https://otx.alienvault.com/pulse/example',
                    'citation': 'Simulated OTX', 'confidence': 'Unverified',
                    'notes': 'Not proof of compromise.'}]}
            if step == 'ip_abuseipdb':
                return {'provider': 'AbuseIPDB', 'findings': []}
            raise AssertionError(step)

        workflows.execute_step = fake
        try:
            with TestClient(app) as client:
                auth = {'Authorization': 'Bearer ' + TOKEN}
                created = client.post('/api/projects', headers=auth, json={'title': 'Domain Chain Test'}).json()
                pid = created['id']
                saved = client.put(f'/api/projects/{pid}', headers=auth, json={
                    'title': 'Domain Chain Test', 'version': created['version'],
                    'nodes': [{'id': 'd1', 'type': 'Domain', 'label': 'example.org'}],
                    'edges': [], 'history': []})
                assert saved.status_code == 200
                async with async_playwright() as p:
                    chromium = os.getenv('ATLAS_TEST_CHROMIUM') or (
                        shutil.which('chromium') if sys.platform.startswith('linux') else None)
                    kwargs = {'executable_path': chromium} if chromium else {}
                    browser = await p.chromium.launch(headless=True, args=['--no-sandbox'], **kwargs)
                    try:
                        page = await browser.new_page(viewport={'width': 1460, 'height': 930})
                        page.set_default_timeout(8000)
                        errors = []
                        page.on('pageerror', lambda error: errors.append(str(error)))

                        async def bridge(path, opts):
                            def transport():
                                response = client.request(opts.get('method', 'GET'), path,
                                                          headers=opts.get('headers', {}),
                                                          content=opts.get('body'))
                                try:
                                    payload = response.json()
                                except ValueError:
                                    payload = {}
                                return {'status': response.status_code, 'payload': payload}
                            return await asyncio.to_thread(transport)

                        await page.expose_function('atlasChainBridge', bridge)
                        script = '''<script>window.fetch=async(path,opts={})=>{
                          const r=await window.atlasChainBridge(path,opts);
                          return {status:r.status,ok:r.status<400,json:async()=>r.payload};};</script>'''
                        html = (ROOT/'app/static/index.html').read_text().replace('<head>', '<head>'+script, 1)
                        await page.set_content(html, wait_until='load')
                        await page.locator('#atlasTokenField').fill(TOKEN)
                        await page.locator('#atlasConnect').click()
                        await page.wait_for_function("document.querySelector('#nodeCount')?.textContent==='1'", timeout=12000)
                        # Open from the graph entity: never run providers on menu open.
                        await page.locator('.entitybutton').filter(has_text='example.org').click()
                        await page.get_by_role('button', name='Run entity transforms').click()
                        menu = page.locator('#atlasContextTransforms')
                        await menu.get_by_role('menuitem', name='Domain → IP → ASN / Threat').click()
                        await page.wait_for_function("document.querySelector('#wfTemplate')?.value==='domain-infrastructure-chain'", timeout=10000)
                        assert await page.locator('#wfEntities input:checked').count() == 1
                        assert client.get(f'/api/projects/{pid}', headers=auth).json()['edges'] == []
                        await page.locator('#wfStart').click()
                        await page.wait_for_function(
                            "document.querySelector('#wfDetail')?.innerText.includes('awaiting_review')",
                            timeout=15000)
                        assert await page.locator('.atlas-wf-finding').count() == 3
                        assert client.get(f'/api/projects/{pid}', headers=auth).json()['edges'] == []
                        # Selecting an IP-derived finding automatically makes the
                        # explicit DNS prerequisite visible and selected.
                        rows = page.locator('.atlas-wf-finding')
                        await rows.nth(1).locator('input').check()
                        assert await rows.nth(0).locator('input').is_checked()
                        await page.get_by_role('button', name='Import approved findings').click()
                        await page.wait_for_function("document.querySelector('#edgeCount')?.textContent==='2'", timeout=12000)
                        stored = client.get(f'/api/projects/{pid}', headers=auth).json()
                        ip = next(n for n in stored['nodes'] if n['type'] == 'IP Address')
                        assert any(e['source'] == 'd1' and e['target'] == ip['id'] for e in stored['edges'])
                        assert any(e['source'] == ip['id'] and e['target'] != 'd1' for e in stored['edges'])
                        assert not errors, errors
                    finally:
                        await browser.close()
            print('PASS v0.28.4: contextual workflow, public-IP chain, review dependencies, persistence')
        finally:
            workflows.execute_step = old_step
            app.dependency_overrides.clear()
            engine.dispose()
    if previous_token is None: os.environ.pop('ATLAS_API_TOKEN', None)
    else: os.environ['ATLAS_API_TOKEN'] = previous_token
    if previous_require is None: os.environ.pop('ATLAS_REQUIRE_TOKEN', None)
    else: os.environ['ATLAS_REQUIRE_TOKEN'] = previous_require


if __name__ == '__main__':
    asyncio.run(main())
