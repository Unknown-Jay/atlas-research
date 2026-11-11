"""Offline browser coverage for analyst-authored cross-domain scenario links."""
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from playwright.async_api import async_playwright, expect

from browser_runtime import chromium_launch_kwargs
from browser_transform_hub_smoke import TOKEN, free_port, request

ROOT = Path(__file__).resolve().parents[1]


async def run():
    with tempfile.TemporaryDirectory() as folder:
        base = f'http://127.0.0.1:{free_port()}'
        env = {**os.environ, 'DATABASE_URL': f'sqlite:///{folder}/scenario.sqlite3',
               'ATLAS_API_TOKEN': TOKEN, 'ATLAS_REQUIRE_TOKEN': '1', 'ATLAS_ACCESS_MODE': 'legacy',
               'ATLAS_MONITORING_ENABLED': '0', 'ATLAS_AI_PROVIDER': 'off'}
        subprocess.run([sys.executable, '-m', 'alembic', 'upgrade', 'head'],
                       cwd=ROOT, env=env, check=True, capture_output=True, timeout=40)
        server = subprocess.Popen(
            [sys.executable, '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1',
             '--port', base.rsplit(':', 1)[1]], cwd=ROOT, env=env,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(80):
                try:
                    with urlopen(base + '/api/health', timeout=.4):
                        break
                except Exception:
                    await asyncio.sleep(.12)
            else:
                raise AssertionError('Atlas API did not start')
            pid = request(base, '/api/projects', 'POST', {'title': 'Scenario fusion fixture'})['id']
            graph = {'title': 'Scenario fusion fixture', 'version': 1, 'nodes': [
                {'id': 'company', 'type': 'Organization', 'label': 'Fixture company'},
                {'id': 'place', 'type': 'Place', 'label': 'Fixture region'}],
                'edges': [
                    {'id': 'e1', 'source': 'company', 'target': 'place', 'label': 'reported operation',
                     'citation': 'Corporate fixture record', 'url': 'https://example.org/corporate',
                     'confidence': 'Unverified'},
                    {'id': 'e2', 'source': 'place', 'target': 'company', 'label': 'reported conditions',
                     'citation': 'Humanitarian fixture record', 'url': 'https://example.org/humanitarian',
                     'confidence': 'Unverified'}]}
            request(base, f'/api/projects/{pid}', 'PUT', graph)
            before = request(base, f'/api/projects/{pid}')
            async with async_playwright() as pw:
                browser = await pw.chromium.launch(
                    headless=True, **chromium_launch_kwargs(), args=['--no-sandbox', '--disable-dev-shm-usage'])
                page = await browser.new_page(viewport={'width': 1480, 'height': 1000})
                errors = []
                page.on('pageerror', lambda exc: errors.append(str(exc)))

                reject_next_save = True

                async def bridge(path, options):
                    nonlocal reject_next_save
                    assert path.startswith('/api/')
                    if reject_next_save and path.endswith('/scenarios/drafts') and options.get('method') == 'POST':
                        reject_next_save = False
                        return {'status': 409, 'payload': {'detail': 'Draft save conflict in fixture'}}
                    def call():
                        body = options.get('body')
                        req = Request(base + path, method=options.get('method', 'GET'),
                                      data=body.encode() if body else None, headers=options.get('headers') or {})
                        try:
                            with urlopen(req, timeout=10) as response:
                                return {'status': response.status, 'payload': json.loads(response.read())}
                        except HTTPError as exc:
                            return {'status': exc.code, 'payload': json.loads(exc.read())}
                    return await asyncio.to_thread(call)

                await page.expose_function('bridgeFetch', bridge)
                script = """<script>window.fetch=async(path,opts={})=>{
                  const response=await window.bridgeFetch(path,opts);
                  return {status:response.status,ok:response.status<400,json:async()=>response.payload};
                };</script>"""
                html = (ROOT / 'app/static/index.html').read_text()
                await page.set_content(html.replace('<head>', '<head>' + script), wait_until='load')
                await page.locator('#atlasTokenField').fill(TOKEN)
                await page.locator('#atlasConnect').click()
                await page.wait_for_function("document.querySelector('#nodeCount')?.textContent==='2'")
                await page.locator('#search').fill('Fixture company')
                await page.locator('.entitybutton').filter(has_text='Fixture company').click()
                await page.locator('.atlas-menu-button').filter(has_text='Scenarios').click()
                await page.get_by_role('menuitem', name='Conflict scenario workbench').click()
                dialog = page.get_by_role('dialog', name='Conflict scenario workbench')
                await dialog.get_by_role('heading', name='Cross-domain evidence hypotheses').wait_for()
                labels = dialog.locator('label')

                def field(name):
                    return labels.filter(has=page.get_by_text(name, exact=True)).locator('select')

                for edge, domain in [('e1', 'corporate'), ('e2', 'humanitarian')]:
                    await field('Assertion to classify').select_option(edge)
                    await field('Research domain').select_option(domain)
                    await dialog.get_by_label('Domain rationale', exact=True).fill('Analyst classification of the cited fixture evidence.')
                    await dialog.get_by_role('button', name='Assign research domain', exact=True).click()
                await field('From assertion').select_option('e1')
                await field('To assertion').select_option('e2')
                await field('Hypothesis alternative').select_option('baseline')
                await dialog.get_by_label('Link rationale', exact=True).fill('The two observations may share operating context; independent verification is required.')
                await dialog.get_by_role('button', name='Add evidence hypothesis', exact=True).click()
                editor = dialog.get_by_label('Scenario plan JSON', exact=True)
                assert len(json.loads(await editor.input_value())['evidenceLinks']) == 1
                await dialog.get_by_role('button', name='Preview alternatives').click()
                await dialog.get_by_text('Analyst hypothesis · context', exact=True).wait_for()
                await expect(dialog.get_by_role('button', name='Export assessment JSON')).to_be_enabled()
                await dialog.get_by_role('button', name='Remove evidence hypothesis', exact=True).click()
                await expect(dialog.get_by_role('button', name='Export assessment JSON')).to_be_disabled()
                assert json.loads(await editor.input_value())['evidenceLinks'] == []
                await dialog.get_by_role('button', name='Undo draft change').click()
                assert len(json.loads(await editor.input_value())['evidenceLinks']) == 1
                page.once('dialog', lambda prompt: asyncio.create_task(prompt.dismiss()))
                await dialog.get_by_role('button', name='Back to graph', exact=True).click()
                await expect(dialog).to_be_visible()
                assert len(json.loads(await editor.input_value())['evidenceLinks']) == 1
                await dialog.get_by_role('button', name='Save draft', exact=True).click()
                await expect(dialog.get_by_text('Draft save conflict in fixture', exact=True)).to_be_visible()
                assert len(json.loads(await editor.input_value())['evidenceLinks']) == 1
                await dialog.get_by_role('button', name='Save draft', exact=True).click()
                await expect(dialog.get_by_text('Saved Regional security outlook · revision 1.', exact=True)).to_be_visible()
                await dialog.get_by_role('button', name='Back to graph', exact=True).click()
                await expect(dialog).to_be_hidden()
                await expect(page.locator('#search')).to_have_value('Fixture company')
                await expect(page.locator('.entitybutton.active')).to_contain_text('Fixture company')
                await page.locator('.atlas-menu-button').filter(has_text='Scenarios').click()
                await page.get_by_role('menuitem', name='Conflict scenario workbench').click()
                await dialog.get_by_role('button', name='Open draft', exact=True).click()
                await expect(dialog.get_by_text('Opened Regional security outlook · revision 1.', exact=True)).to_be_visible()
                assert len(json.loads(await editor.input_value())['evidenceLinks']) == 1
                await page.evaluate('history.back()')
                await expect(dialog).to_be_hidden()
                await expect(page.locator('#search')).to_have_value('Fixture company')
                assert request(base, f'/api/projects/{pid}') == before
                assert not errors, errors
                await browser.close()
            print('PASS scenario fusion: domain assignments, cited hypothesis, preview, removal, undo, graph unchanged')
        finally:
            server.terminate()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()


if __name__ == '__main__':
    asyncio.run(run())
