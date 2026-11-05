"""v0.28.2 browser smoke: inspect IP intelligence and approve one finding.

The test starts a disposable local Atlas DB. No external provider calls or keys
are used, and no screenshots are written to Linux-specific absolute paths.
Run: python3 tests/browser_infrastructure_intel_smoke.py
"""
import asyncio
import json
import os
from pathlib import Path
import socket
import shutil
import subprocess
import sys
import tempfile
from urllib.request import Request, urlopen
from urllib.error import HTTPError

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]
TOKEN = 'atlas-v0282-browser-test-token-123456789'


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


async def main():
    with tempfile.TemporaryDirectory() as folder:
        port = free_port()
        env = {**os.environ,
               'DATABASE_URL': f'sqlite:///{folder}/atlas.db',
               'ATLAS_API_TOKEN': TOKEN, 'ATLAS_REQUIRE_TOKEN': '1',
               'ATLAS_OTX_API_KEY': 'local-test-key',
               'ATLAS_ABUSEIPDB_API_KEY': 'local-test-key',
               'ATLAS_DISABLED_CONNECTORS': ''}
        migrate = subprocess.run([sys.executable, '-m', 'alembic', 'upgrade', 'head'],
                                 cwd=ROOT, env=env, capture_output=True, text=True)
        assert migrate.returncode == 0, migrate.stderr
        server = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'app.main:app',
                                   '--host', '127.0.0.1', '--port', str(port)],
                                  cwd=ROOT, env=env,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            base = f'http://127.0.0.1:{port}'
            for _ in range(80):
                try:
                    with urlopen(base + '/api/health', timeout=.4) as response:
                        if response.status == 200:
                            break
                except Exception:
                    await asyncio.sleep(.12)
            else:
                raise AssertionError('Disposable Atlas server failed to start')
            async with async_playwright() as pw:
                # Managed Chromium on macOS; Linux may supply system Chromium in CI.
                browser_binary = os.environ.get('ATLAS_TEST_CHROMIUM') or (
                    shutil.which('chromium') if sys.platform.startswith('linux') else None)
                options = {'executable_path': browser_binary} if browser_binary else {}
                browser = await pw.chromium.launch(headless=True, args=['--no-sandbox'], **options)
                page = await browser.new_page(viewport={'width': 1440, 'height': 900})
                failures = []
                page.on('pageerror', lambda error: failures.append(str(error)))
                example_otx = {'provider': 'AlienVault OTX', 'subject': 'example.org',
                               'status': 'found', 'metadata': {'pulseCount': 2,
                                 'checkedAt': '2026-11-05T20:00:00+00:00'},
                               'notice': 'Community pulse references are not proof of attribution.',
                               'findings': [{'type': 'Dataset', 'label': 'OTX pulse: Test campaign',
                                 'relation': 'indicator mentioned in OTX pulse (candidate)',
                                 'sourceUrl': 'https://otx.alienvault.com/pulse/0123456789abcdef01234567',
                                 'citation': 'OTX checked test',
                                 'notes': 'Test provider finding. Not proof of attribution.',
                                 'confidence': 'Unverified'}]}
                example_abuse = {'provider': 'AbuseIPDB', 'subject': '8.8.8.8',
                                 'status': 'found', 'metadata': {'abuseConfidenceScore': 15,
                                      'totalReports': 2, 'maxAgeInDays': 90,
                                      'checkedAt': '2026-11-05T20:00:00+00:00'},
                                 'notice': 'Not proof of ownership.', 'findings': []}
                async def routed(path, opts):
                    if path == '/api/transforms/infrastructure':
                        payload = json.loads(opts.get('body') or '{}')
                        response = example_otx if payload['provider'] == 'otx' else example_abuse
                        return {'status': 200, 'payload': response}
                    def send():
                        payload = opts.get('body')
                        req = Request(base + path, method=opts.get('method', 'GET'),
                                      data=payload.encode() if payload else None,
                                      headers=opts.get('headers') or {})
                        try:
                            with urlopen(req, timeout=10) as res:
                                return {'status': res.status, 'payload': json.loads(res.read())}
                        except HTTPError as ex:
                            return {'status': ex.code, 'payload': json.loads(ex.read())}
                    return await asyncio.to_thread(send)
                await page.expose_function('bridgeFetch', routed)
                bridge = """<script>window.fetch=async (path,opts={})=>{
                  const r=await window.bridgeFetch(path,opts);
                  return {status:r.status,ok:r.status<400,json:async()=>r.payload};};</script>"""
                html = (ROOT / 'app/static/index.html').read_text().replace('<head>', '<head>' + bridge)
                await page.set_content(html, wait_until='load')
                await page.locator('#atlasTokenField').fill(TOKEN)
                await page.locator('#atlasConnect').click()
                await page.wait_for_function("document.querySelector('#syncState').textContent.includes('Saved to database')", timeout=12000)
                await page.locator('.atlas-menu-button').filter(has_text='Research').click()
                await page.get_by_role('menuitem', name='Intelligence Sources').click()
                await page.locator('#atlasSourceProvider').select_option('otx')
                await page.locator('#atlasSourceValue').fill('example.org')
                await page.locator('#atlasSourceForm button[type=submit]').click()
                await page.locator('.transformitem').first.wait_for(timeout=10000)
                assert 'community pulses mentioning indicator: 2' in (await page.locator('#transformBody').inner_text()).lower()
                # Results are not automatically graph-committed.
                assert await page.locator('#edgeCount').inner_text() == '0'
                await page.locator('#commitTransform').click()
                await page.wait_for_function("document.querySelector('#edgeCount').textContent==='1'", timeout=10000)
                await page.wait_for_function("document.querySelector('#syncState').textContent.includes('Saved to database')", timeout=10000)
                # 0 findings still gives a meaningful reputation summary.
                await page.locator('.atlas-menu-button').filter(has_text='Research').click()
                await page.get_by_role('menuitem', name='Intelligence Sources').click()
                await page.locator('#atlasSourceProvider').select_option('abuseipdb')
                await page.locator('#atlasSourceValue').fill('8.8.8.8')
                await page.locator('#atlasSourceForm button[type=submit]').click()
                await page.wait_for_function("document.querySelector('#transformBody').textContent.includes('15/100')", timeout=10000)
                assert await page.locator('#edgeCount').inner_text() == '1'
                assert not failures, failures
                await browser.close()
        finally:
            server.terminate()
            try:
                server.wait(timeout=4)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()
    print('PASS: v0.28.2 OTX/AbuseIPDB review, approved persistence, no auto-import or JS errors')


if __name__ == '__main__':
    asyncio.run(main())
