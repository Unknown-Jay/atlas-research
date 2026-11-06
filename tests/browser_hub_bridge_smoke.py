"""Optional authenticated Chromium smoke test for v0.27.2 hub-and-bridge layout.

Run: python tests/browser_hub_bridge_smoke.py
Uses a disposable SQLite database; never touches the active Atlas deployment.
"""
import asyncio
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient
from playwright.async_api import async_playwright
from browser_runtime import chromium_launch_kwargs, screenshot_target
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.database import Base, get_db
from app.main import app

ROOT = Path(__file__).resolve().parents[1]


def node_positions(project):
    return {n['id']: (n['x'], n['y']) for n in project['nodes']}


async def run():
    token = 'atlas-browser-hub-bridge-temporary-token'
    previous = {k: os.environ.get(k) for k in ('ATLAS_API_TOKEN', 'ATLAS_REQUIRE_TOKEN')}
    os.environ['ATLAS_API_TOKEN'] = token
    os.environ['ATLAS_REQUIRE_TOKEN'] = '1'
    try:
        with tempfile.TemporaryDirectory() as folder:
            engine = create_engine(f'sqlite:///{folder}/test.db', connect_args={'check_same_thread': False})
            Base.metadata.create_all(engine)
            session = sessionmaker(bind=engine, expire_on_commit=False)
            def override_db():
                with session() as db:
                    yield db
            app.dependency_overrides[get_db] = override_db
            try:
                with TestClient(app) as client:
                    headers = {'Authorization': 'Bearer ' + token}
                    created = client.post('/api/projects', json={'title': 'Hub and bridge smoke'}, headers=headers)
                    assert created.status_code == 201, created.text
                    pid = created.json()['id']
                    nodes = [
                        {'id': 'A', 'type': 'Person', 'label': 'Actor A', 'x': 0, 'y': 0},
                        {'id': 'B', 'type': 'Event', 'label': 'Central event B', 'x': 0, 'y': 0},
                        {'id': 'mid', 'type': 'Organization', 'label': 'Low-degree bridge', 'x': 0, 'y': 0},
                    ]
                    edges = [
                        {'id': 'cross1', 'source': 'A', 'target': 'mid', 'label': 'documented relation', 'confidence': 'Documented', 'citation': 'Synthetic evidence'},
                        {'id': 'cross2', 'source': 'mid', 'target': 'B', 'label': 'reported relation', 'confidence': 'Unverified', 'citation': 'Synthetic claim'},
                    ]
                    for i in range(8):
                        nodes.extend(({'id': f'a{i}', 'type': 'Place', 'label': f'A satellite {i}', 'x': 0, 'y': 0},
                                      {'id': f'b{i}', 'type': 'Domain', 'label': f'B satellite {i}', 'x': 0, 'y': 0}))
                        edges.extend(({'id': f'ea{i}', 'source': 'A', 'target': f'a{i}', 'label': 'relates to', 'confidence': 'Probable'},
                                      {'id': f'eb{i}', 'source': 'B', 'target': f'b{i}', 'label': 'relates to', 'confidence': 'Probable'}))
                    original = {'title': 'Hub and bridge smoke', 'version': created.json()['version'],
                                'isDemo': False, 'nodes': nodes, 'edges': edges, 'history': []}
                    uploaded = client.put(f'/api/projects/{pid}', headers=headers, json=original)
                    assert uploaded.status_code == 200, uploaded.text
                    before = node_positions(client.get(f'/api/projects/{pid}', headers=headers).json())
                    async def poll_project(predicate, timeout=8):
                        deadline = asyncio.get_running_loop().time() + timeout
                        while asyncio.get_running_loop().time() < deadline:
                            state = client.get(f'/api/projects/{pid}', headers=headers).json()
                            if predicate(state):
                                return state
                            await asyncio.sleep(.17)
                        raise AssertionError('Atlas did not save the expected graph state')
                    async with async_playwright() as p:
                        browser = await p.chromium.launch(**chromium_launch_kwargs(),  headless=True,
                                                          args=['--no-sandbox', '--disable-dev-shm-usage'])
                        try:
                            page = await browser.new_page(viewport={'width': 1440, 'height': 900})
                            errors = []
                            page.on('pageerror', lambda error: errors.append(str(error)))
                            async def bridge(path, opts):
                                def request():
                                    res = client.request(opts.get('method', 'GET'), path,
                                                         headers=opts.get('headers', {}), content=opts.get('body'))
                                    try:
                                        body = res.json()
                                    except Exception:
                                        body = {}
                                    return {'status': res.status_code, 'body': body}
                                return await asyncio.to_thread(request)
                            await page.expose_function('atlasBrowserFetch', bridge)
                            shim = '''<script>window.fetch=async(path,opts={})=>{const r=await atlasBrowserFetch(path,opts);return {status:r.status,ok:r.status<400,json:async()=>r.body};};</script>'''
                            html = (ROOT / 'app/static/index.html').read_text().replace('<head>', '<head>' + shim, 1)
                            page.on('dialog', lambda dialog: asyncio.create_task(dialog.accept()))
                            await page.set_content(html, wait_until='load')
                            await page.locator('#atlasTokenField').fill(token)
                            await page.locator('#atlasConnect').click()
                            await page.wait_for_function("document.querySelector('#syncState')?.textContent.includes('Saved to database')", timeout=10000)
                            assert await page.locator('#atlasLayout option[value=hubs]').count() == 1
                            assert await page.locator('#atlasLayout option[value=hubs-focus]').count() == 1
                            await page.locator('#atlasLayout').select_option('hubs')
                            await page.wait_for_function("document.querySelector('#syncState')?.textContent.includes('Saved to database')", timeout=10000)
                            await page.wait_for_timeout(350)
                            after = await poll_project(lambda state: node_positions(state) != before)
                            positions = node_positions(after)
                            assert before != positions, 'layout did not save new coordinates'
                            assert len(after['nodes']) == len(nodes) and len(after['edges']) == len(edges), 'graph data was altered'
                            assert {e['id'] for e in after['edges']} == {e['id'] for e in edges}, 'relationship IDs changed'
                            assert abs(positions['A'][0] - positions['B'][0]) > 950, positions
                            lo, hi = sorted((positions['A'][0], positions['B'][0]))
                            assert lo < positions['mid'][0] < hi, positions
                            # Use the actual command center for Undo, focused anchoring, and Redo.
                            await page.locator('.atlas-menu-button').filter(has_text='Tools').click()
                            await page.get_by_role('menuitem', name='Command center · Dock').click(timeout=8000)
                            async def command(value):
                                await page.locator('#opsInput').fill(value)
                                await page.locator('#opsInput').press('Enter')
                                await page.wait_for_timeout(500)
                            await command('graph undo')
                            undone = await poll_project(lambda state: node_positions(state) == before)
                            assert node_positions(undone) == before, 'Undo did not restore original coordinates'
                            await command('graph redo')
                            redone = await poll_project(lambda state: node_positions(state) == positions)
                            assert node_positions(redone) == positions, 'Redo did not restore layout'
                            await command('entity focus a0')
                            await command('graph layout hubs focus')
                            await command('project save')
                            focused = await poll_project(lambda state: node_positions(state) != positions)
                            f = node_positions(focused)
                            assert f != positions, 'selected anchor should alter the layout'
                            assert abs(f['a0'][0] - f['A'][0]) + abs(f['a0'][1] - f['A'][1]) > 400
                            assert len(focused['edges']) == len(edges)
                            assert not errors, errors
                            print('PASS: automatic hubs, bridge placement, saved positions, Undo/Redo, selected anchor and no page errors')
                        finally:
                            await browser.close()
            finally:
                app.dependency_overrides.clear()
                engine.dispose()
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


if __name__ == '__main__':
    asyncio.run(run())
