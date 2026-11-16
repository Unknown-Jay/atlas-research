"""Optional browser integration smoke test. Requires playwright + Chromium.

Run: python tests/browser_smoke.py
"""
import asyncio
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen, Request
from urllib.error import HTTPError

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]


TOKEN="atlas-browser-smoke-token-at-least-24-chars"

def port_free():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


async def main():
    with tempfile.TemporaryDirectory() as tmp:
        port = port_free()
        env = {**os.environ, "DATABASE_URL": "sqlite:///" + str(Path(tmp) / "atlas-test.db"),
               "ATLAS_API_TOKEN": TOKEN, "ATLAS_REQUIRE_TOKEN": "1"}
        migrate = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"],
                                 cwd=ROOT, env=env, capture_output=True, text=True)
        assert migrate.returncode == 0, migrate.stderr
        server = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
                                  cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        base = f"http://127.0.0.1:{port}"
        try:
            for _ in range(60):
                try:
                    with urlopen(base + "/api/health", timeout=.5) as r:
                        if r.status == 200:
                            break
                except Exception:
                    await asyncio.sleep(.15)
            else:
                raise AssertionError("Server did not start; check environment and migrations")
            async with async_playwright() as pw:
                chromium = os.environ.get("CHROMIUM_PATH", "/usr/bin/chromium" if Path("/usr/bin/chromium").exists() else None)
                browser = await pw.chromium.launch(headless=True, executable_path=chromium, args=["--no-sandbox"])
                page = await browser.new_page(viewport={"width": 1510, "height": 940}, device_scale_factor=1, accept_downloads=True)
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                async def bridge_fetch(path, opts):
                    def req():
                        target = base + path
                        body = opts.get("body")
                        headers = opts.get("headers") or {}
                        request = Request(target, method=opts.get("method", "GET"),
                                          data=body.encode("utf-8") if body else None,
                                          headers=headers)
                        try:
                            with urlopen(request, timeout=10) as response:
                                return {"status": response.status, "payload": json.loads(response.read())}
                        except HTTPError as exc:
                            return {"status": exc.code, "payload": json.loads(exc.read())}
                    return await asyncio.to_thread(req)
                bridge_state = [bridge_fetch]
                async def call_bridge(path, opts):
                    return await bridge_state[0](path, opts)
                await page.expose_function("bridgeFetch", call_bridge)
                bridge = """<script>
                window.fetch = async (path, opts={}) => {
                    const response = await window.bridgeFetch(path, opts);
                    return {status: response.status, ok: response.status < 400,
                            json: async () => response.payload};
                };
                </script>"""
                page_html=(ROOT / "app/static/index.html").read_text().replace('<head>', '<head>'+bridge)
                await page.set_content(page_html, wait_until="load")
                await page.locator("#atlasTokenField").wait_for(state="visible", timeout=8000)
                await page.locator("#atlasTokenField").fill(TOKEN)
                await page.locator("#atlasConnect").click()
                await page.wait_for_function("document.querySelector('#syncState').textContent.includes('Saved to database')", timeout=8000)
                assert await page.locator("#nodeCount").inner_text() == "0"
                await page.locator("#leadInput").fill("example.org")
                await page.locator("#quickAdd").click()
                assert await page.locator("#nodeCount").inner_text() == "1"
                await page.wait_for_function("document.querySelector('#syncState').textContent.includes('Saved to database · v2')", timeout=8000)
                await page.set_content(page_html, wait_until="load")
                # about:blank used by this browser bridge cannot persist sessionStorage.
                # On a served same-origin page the tab session token persists naturally.
                await page.locator("#atlasTokenField").wait_for(state="visible", timeout=8000)
                await page.locator("#atlasTokenField").fill(TOKEN)
                await page.locator("#atlasConnect").click()
                await page.wait_for_function("document.querySelector('#nodeCount').textContent==='1'", timeout=8000)
                assert "example.org" in await page.locator("#entityList").inner_text()
                # Mock the backend adapter output; the API's provider normalization is tested separately.
                # The provider adapter test uses offline fixtures; for the browser
                # test replace just this external provider's return value.
                real_bridge = bridge_fetch
                async def mocked_bridge(path, opts):
                    if path == "/api/transforms/rdap":
                        return {"status": 200, "payload": {
                            "provider":"RDAP", "subject":"example.org", "notice":"Public registry response (simulated)",
                            "findings":[{"type":"Domain","label":"ns1.example.org","relation":"RDAP nameserver",
                                         "sourceUrl":"https://rdap.registry.example/domain/example.org",
                                         "citation":"RDAP nameserver record", "notes":"No ownership implication", "externalId":""}]}}
                    return await real_bridge(path, opts)
                # Playwright exposed functions cannot be redefined. Switch the Python-side callback.
                bridge_state[0] = mocked_bridge
                await page.locator("#entityList button").first.click()
                await page.locator("#atlasResearchTools summary").click()
                await page.get_by_role("button",name="RDAP registration").click()
                await page.locator(".transformitem").first.wait_for()
                await page.locator("#commitTransform").click()
                await page.wait_for_function("document.querySelector('#edgeCount').textContent==='1'")
                await page.wait_for_function("document.querySelector('#syncState').textContent.includes('Saved to database · v3')", timeout=8000)
                await page.set_content(page_html, wait_until="load")
                await page.locator("#atlasTokenField").wait_for(state="visible", timeout=8000)
                await page.locator("#atlasTokenField").fill(TOKEN)
                await page.locator("#atlasConnect").click()
                await page.wait_for_function("document.querySelector('#edgeCount').textContent==='1'", timeout=8000)
                assert await page.locator("#nodeCount").inner_text()=="2"
                assert "RDAP" in await page.locator("#runLog").inner_text()
                response=await bridge_fetch("/api/projects", {"method":"GET", "headers": {"Authorization": "Bearer "+TOKEN}})
                record=response["payload"][0]
                graph=(await bridge_fetch("/api/projects/"+record["id"], {"method":"GET", "headers": {"Authorization": "Bearer "+TOKEN}}))["payload"]
                assert graph["edges"][0]["citation"] == "RDAP nameserver record"
                assert graph["edges"][0]["provider"] == "RDAP"
                assert graph["history"][0]["count"] == 1
                # The new review uses the saved graph and must not mutate it.
                await page.locator(".atlas-primary-nav button").filter(has_text="Evidence").click()
                await page.locator("#evidenceContents .evidence-metrics").wait_for(timeout=8000)
                review_text = await page.locator("#evidenceContents").inner_text()
                assert "Saved project:" in review_text
                assert "Review source quality" in review_text or "Unverified relationship" in review_text
                await page.screenshot(path=str(ROOT / "atlas_phase5_preview.png"), full_page=True)
                await page.get_by_role("button", name="Close evidence review").click()
                # Offline simulated model responses: verifies UI and evidence references
                # without requiring an external AI subscription or disclosing research.
                prior_bridge = bridge_state[0]
                async def mock_ai(path, opts):
                    if path == '/api/assistant/status':
                        return {'status': 200, 'payload': {'provider':'openai','configured':True,'model':'mock-model'}}
                    if path.endswith('/assistant') and opts.get('method') == 'POST':
                        return {'status': 200, 'payload': {
                            'provider':'openai','model':'mock-model','graphVersion':3,'partialGraph':False,
                            'answer':'The nameserver relationship is cited [R1]. <script>not executable</script>',
                            'references':[{'ref':'R1','edgeId':'test','from':'example.org',
                                           'to':'ns1.example.org','relationship':'RDAP nameserver',
                                           'citation':'RDAP nameserver record','confidence':'Unverified',
                                           'url':'https://example.org/registry'}],
                            'note':'AI interpretation requires human review.'}}
                    return await prior_bridge(path, opts)
                bridge_state[0] = mock_ai
                await page.locator('.atlas-primary-nav button').filter(has_text='AI Assistant').click()
                await page.locator('#aiQuestion').fill('What supports this relationship?')
                await page.get_by_role('button', name='Analyze saved graph').click()
                await page.locator('.ai-answer').wait_for(timeout=8000)
                assert '[R1]' in await page.locator('.ai-answer').inner_text()
                assert await page.locator('.ai-output .evidence-item').count() == 1
                assert await page.locator('.ai-answer script').count() == 0
                await page.screenshot(path=str(ROOT / 'atlas_phase5_ai_preview.png'), full_page=True)
                await page.get_by_role('button', name='Close research assistant').click()
                latest_graph=(await bridge_fetch("/api/projects/"+record["id"],
                    {"method": "GET", "headers": {"Authorization": "Bearer "+TOKEN}}))["payload"]
                assert latest_graph["version"] == graph["version"]
                # A new project must not replace or erase the previous graph.
                page.once("dialog", lambda dialog: asyncio.create_task(dialog.accept()))
                await page.locator("#newBlank").click()
                await page.wait_for_function("document.querySelector('#nodeCount').textContent==='0'")
                await page.wait_for_function("document.querySelector('#serverProjects').options.length===2")
                await page.get_by_role('button', name='Case', exact=True).click()
                await page.get_by_role('menuitem', name='Change case…').click()
                chooser = page.get_by_role('dialog', name='Change case')
                await chooser.get_by_label('Available cases').select_option(record["id"])
                open_case = chooser.get_by_role('button', name='Open selected case')
                if await open_case.is_enabled():
                    await open_case.click()
                else:
                    await chooser.get_by_role('button', name='Cancel').click()
                await chooser.wait_for(state='hidden')
                await page.wait_for_function("document.querySelector('#edgeCount').textContent==='1'")
                assert await page.locator("#nodeCount").inner_text()=="2"
                await page.screenshot(path=str(ROOT / "atlas_phase4_preview.png"), full_page=True)
                # Phase 5.3 UI productivity checks: filtering, palette, minimap, and visual preview.
                page.once("dialog", lambda dialog: asyncio.create_task(dialog.accept()))
                await page.locator("#sample").click()
                await page.wait_for_function("Number(document.querySelector('#nodeCount').textContent) >= 5", timeout=8000)
                assert await page.locator("#atlasCoverage").inner_text()
                assert await page.locator('.atlas-world-map svg').is_visible()
                assert await page.locator('#atlasHeroName').is_visible()
                assert await page.locator('.atlas-evidence-ring').is_visible()
                assert await page.locator('.atlas-side-nav .atlas-side-action').count() == 4
                assert await page.locator("#atlasHudStatus").is_visible()
                assert not await page.locator(".atlas-minimap canvas").is_visible()
                display = page.get_by_role('button', name='Display', exact=True)
                await display.click()
                await page.get_by_role('menuitem', name='Toggle minimap').click()
                assert await page.locator(".atlas-minimap canvas").is_visible()
                full_count = await page.locator("#entityList button").count()
                await page.locator("#atlasTypeFilter").select_option("Domain")
                assert await page.locator("#entityList button").count() < full_count
                await page.locator("#atlasTypeFilter").select_option("All")
                await page.keyboard.press("Control+k")
                assert await page.locator("#atlasCommandSearch").is_visible()
                await page.locator("#atlasCommandSearch").fill("Fit graph")
                assert await page.locator(".atlas-command-item").count() == 1
                await page.locator(".atlas-command-item").click()
                assert not await page.locator("#atlasCommandSearch").is_visible()
                await page.wait_for_timeout(350)
                # Phase 5.4 premium UI: source-aware tabs, live analytics,
                # and a graph layout command that actually changes positions.
                summary = page.get_by_role('button', name='Investigation summary')
                await summary.click()
                assert await page.locator('.atlas-summary-table').is_visible()
                await page.keyboard.press('Escape')
                assert await summary.get_attribute('aria-expanded') == 'false'
                assert await page.locator('#atlasStageProject').inner_text() == 'OSINT Network · Demo'
                await page.locator('#entityList button').first.click()
                await page.get_by_role('tab', name='Evidence', exact=True).click()
                assert 'DEMO / fabricated example' in await page.locator('#atlasInspectorEvidence').inner_text()
                await page.get_by_role('tab', name='Connections', exact=True).click()
                assert await page.locator('#atlasInspectorConnections .relation').count() > 0
                await page.get_by_role('tab', name='Details', exact=True).click()
                page.once('dialog', lambda dialog: asyncio.create_task(dialog.accept()))
                await page.locator('#atlasLayout').select_option('radial')
                assert await page.locator('#atlasLayout').input_value() == 'manual'
                await page.wait_for_timeout(2900)
                await page.locator('.sidebar').evaluate('(el) => { el.scrollTop = 0; }')
                await page.screenshot(path=str(ROOT / "atlas_v0_8_ui_preview.png"), full_page=True)
                await page.set_viewport_size({'width': 430, 'height': 860})
                await page.wait_for_timeout(300)
                assert await page.locator('.atlas-command-trigger').is_visible()
                assert await page.locator('#graph').is_visible()
                assert await page.locator('#atlasTypeFilter').is_visible()
                assert not await page.locator('.atlas-minimap').is_visible()
                dimensions=await page.evaluate("() => ({viewport:innerWidth, page:document.documentElement.scrollWidth})")
                assert dimensions['page'] <= dimensions['viewport']+1, dimensions
                await page.screenshot(path=str(ROOT / "atlas_v0_8_mobile_preview.png"), full_page=True)
                if errors:
                    raise AssertionError("JS errors: " + str(errors))
                print("PASS: browser login, persistence, transforms, evidence review, AI, v0.10 graph and inspector, filter, minimap")
                await browser.close()
        finally:
            server.terminate()
            try:
                server.wait(timeout=6)
            except subprocess.TimeoutExpired:
                server.kill()


if __name__ == "__main__":
    asyncio.run(main())
