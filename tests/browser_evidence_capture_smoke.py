"""v0.31.1 Chromium smoke: manually preserved text and screenshot, hash verification.

Starts isolated SQLite plus real Alembic migration and the actual local Atlas API.
Does not contact external websites or providers. No writes to the user's database.
"""
import asyncio
import base64
import json
import os
from hashlib import sha256
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from playwright.async_api import async_playwright
from browser_runtime import chromium_launch_kwargs

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
TOKEN = 'atlas-evidence-browser-token-0123456789012345'
TEXT = 'Public registry excerpt / evidence preserved in Atlas 0.31.1'
PNG = b'\x89PNG\r\n\x1a\n' + b'Atlas screenshot specimen'


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def request(base, path, method='GET', payload=None, binary=False):
    headers = {'Authorization': 'Bearer ' + TOKEN}
    body = None
    if payload is not None:
        headers['Content-Type'] = 'application/json'
        body = json.dumps(payload).encode()
    with urlopen(Request(base+path, method=method, headers=headers, data=body), timeout=15) as response:
        contents = response.read()
        return contents if binary else json.loads(contents)


async def run():
    with tempfile.TemporaryDirectory() as workspace:
        port = free_port()
        base = f'http://127.0.0.1:{port}'
        env = {**os.environ, 'DATABASE_URL': f'sqlite:///{workspace}/capture.sqlite3',
               'ATLAS_ACCESS_MODE': 'legacy', 'ATLAS_REQUIRE_TOKEN': '1',
               'ATLAS_API_TOKEN': TOKEN, 'ATLAS_MONITORING_ENABLED': '0',
               'ATLAS_AI_PROVIDER': 'off'}
        migration = subprocess.run([sys.executable, '-m', 'alembic', 'upgrade', 'head'],
            cwd=ROOT, env=env, capture_output=True, text=True, timeout=50)
        assert migration.returncode == 0, migration.stderr
        process = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'app.main:app', '--host',
            '127.0.0.1', '--port', str(port)], cwd=ROOT, env=env,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(100):
                try:
                    with urlopen(base+'/api/health', timeout=.4):
                        break
                except Exception:
                    await asyncio.sleep(.15)
            else:
                raise AssertionError('Disposable Atlas API did not become ready')
            pid = request(base, '/api/projects', 'POST', {'title': 'Evidence browser smoke'})['id']
            version = request(base, f'/api/projects/{pid}', 'PUT', {
                'title': 'Evidence browser smoke', 'version': 1,
                'nodes': [{'id': 'domain', 'type': 'Domain', 'label': 'example.org'}],
                'edges': []})['version']
            assert version == 2
            async with async_playwright() as pw:
                browser = await pw.chromium.launch(headless=True,
                    **chromium_launch_kwargs(), args=['--no-sandbox','--disable-dev-shm-usage'])
                try:
                    page = await browser.new_page(viewport={'width': 1500, 'height': 960}, accept_downloads=True)
                    errors = []
                    page.on('pageerror', lambda e: errors.append(str(e)))
                    # This is also compatible with constrained CI environments where
                    # Chromium's direct loopback network access is disabled.
                    async def bridge(path, options=None):
                        options = options or {}
                        def call():
                            incoming_headers = dict(options.get('headers') or {})
                            body = options.get('body')
                            outgoing = Request(base + path, method=options.get('method', 'GET'),
                                data=body.encode() if isinstance(body, str) else None,
                                headers=incoming_headers)
                            try:
                                with urlopen(outgoing, timeout=12) as res:
                                    return {'status': res.status, 'bodyBase64': base64.b64encode(res.read()).decode(),
                                        'headers': dict(res.headers)}
                            except HTTPError as res:
                                return {'status': res.code, 'bodyBase64': base64.b64encode(res.read()).decode(),
                                    'headers': dict(res.headers)}
                        return await asyncio.to_thread(call)
                    await page.expose_function('bridgeFetch', bridge)
                    script = '''<script>window.fetch=async(path,options={})=>{
                        const r=await window.bridgeFetch(path,options);
                        const binary=atob(r.bodyBase64||'');
                        const bytes=Uint8Array.from(binary,c=>c.charCodeAt(0));
                        return new Response(bytes,{status:r.status,headers:r.headers});
                    };</script>'''
                    html = (ROOT / 'app/static/index.html').read_text(encoding='utf-8')
                    await page.set_content(html.replace('<head>', '<head>'+script),wait_until='load')
                    await page.locator('#atlasTokenField').fill(TOKEN)
                    await page.locator('#atlasConnect').click()
                    await page.wait_for_function("document.querySelector('#nodeCount')?.textContent==='1'", timeout=12000)
                    await page.locator('.atlas-menu-button').filter(has_text='Cases').click()
                    await page.get_by_role('menuitem', name='Evidence Vault · preserved sources').click()
                    await page.locator('#atlasEvidenceVault').wait_for(state='visible', timeout=7000)
                    await page.locator('#atlasVaultName').fill('Public source excerpt')
                    await page.locator('#atlasVaultUrl').fill('https://example.org/public')
                    await page.locator('#atlasVaultText').fill(TEXT)
                    await page.locator('#atlasVaultSave').click()
                    await page.get_by_text('Preserved 60 bytes', exact=False).wait_for(timeout=12000)
                    await page.get_by_role('button', name='Verify SHA-256').first.click()
                    await page.wait_for_function("document.querySelector('#atlasVaultMessage')?.textContent?.startsWith('Verified ')", timeout=9000)
                    async with page.expect_download(timeout=12000) as captured:
                        await page.get_by_role('button', name='Download original').first.click()
                    downloaded = await captured.value
                    file_path = await downloaded.path()
                    assert Path(file_path).read_bytes() == TEXT.encode()

                    await page.locator('#atlasVaultName').fill('Screenshot from investigator')
                    await page.locator('#atlasVaultType').select_option('image/png')
                    await page.locator('#atlasVaultFile').set_input_files({
                        'name': 'screenshot.png', 'mimeType': 'image/png', 'buffer': PNG})
                    await page.locator('#atlasVaultSave').click()
                    await page.locator('#atlasVaultList .atlas-vault-item').nth(1).wait_for(timeout=12000)
                    items = request(base, f'/api/projects/{pid}/evidence-captures')
                    assert len(items) == 2
                    assert {r['contentSha256'] for r in items} == {sha256(TEXT.encode()).hexdigest(), sha256(PNG).hexdigest()}
                    assert request(base, f'/api/projects/{pid}')['version'] == 2
                    assert request(base, f'/api/projects/{pid}/evidence-captures/manifest')['count'] == 2
                    assert not errors, errors
                finally:
                    await browser.close()
            print('PASS: Evidence Vault paste, PNG file, SHA-256 verification, exact-byte download, manifest and unchanged graph')
        finally:
            process.terminate()
            try:
                process.wait(timeout=6)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


if __name__ == '__main__':
    asyncio.run(run())
