"""v0.31.3 browser smoke: dashboard, prioritized change, review note, reopen, no graph mutation.

Run: python tests/browser_monitoring_smoke.py
"""
import asyncio
import os
import tempfile
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from playwright.async_api import async_playwright, expect
from browser_runtime import chromium_launch_kwargs, screenshot_target
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.database import Base,get_db
from app.main import app
from app import monitoring
from app.models import ResearchMonitor
from datetime import timedelta

ROOT=Path(__file__).resolve().parents[1]
SCREEN=Path(os.environ.get('ATLAS_V0313_SCREENSHOT',str(screenshot_target('atlas_v0313_monitoring_preview.png'))))

async def run():
    token='local-monitoring-testing-token-long-enough'
    previous={k:os.environ.get(k) for k in ('ATLAS_API_TOKEN','ATLAS_REQUIRE_TOKEN','ATLAS_MONITORING_ENABLED')}
    old_sessions=monitoring.SessionLocal
    old_provider=monitoring.check_public_record
    os.environ['ATLAS_API_TOKEN']=token;os.environ['ATLAS_REQUIRE_TOKEN']='1';os.environ['ATLAS_MONITORING_ENABLED']='0'
    checks=[0]
    async def provider(kind,label):
        assert kind=='dns-a' and label=='wikipedia.org'
        checks[0]+=1
        return {'records':['1.1.1.1'] if checks[0]==1 else ['2.2.2.2']},'https://dns.google/resolve?name=wikipedia.org&type=A'
    monitoring.check_public_record=provider
    try:
        with tempfile.TemporaryDirectory() as folder:
            engine=create_engine(f'sqlite:///{folder}/test.db',connect_args={'check_same_thread':False})
            Base.metadata.create_all(engine)
            factory=sessionmaker(bind=engine,expire_on_commit=False)
            monitoring.SessionLocal=factory
            def override():
                with factory() as db:yield db
            app.dependency_overrides[get_db]=override
            try:
                with TestClient(app) as client:
                    headers={'Authorization':'Bearer '+token}
                    p=client.post('/api/projects',headers=headers,json={'title':'Monitoring research demo'}).json()
                    pid=p['id']
                    graph={'version':1,'title':'Monitoring research demo','nodes':[
                        {'id':'d1','label':'wikipedia.org','type':'Domain','x':0,'y':0},
                        {'id':'btc','label':'BTC 1BoatSLRHtKNngkdXEeobR76b53LETtpyT','type':'Dataset','x':50,'y':0}],
                        'edges':[],'history':[]}
                    assert client.put(f'/api/projects/{pid}',json=graph,headers=headers).status_code==200
                    async with async_playwright() as pw:
                        browser=await pw.chromium.launch(**chromium_launch_kwargs(),headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
                        page=await browser.new_page(viewport={'width':1520,'height':950})
                        errors=[];page.on('pageerror',lambda exc:errors.append(str(exc)))
                        async def bridge(path,opts):
                            def call():
                                res=client.request(opts.get('method','GET'),path,headers=opts.get('headers',{}),content=opts.get('body'))
                                try:data=res.json()
                                except Exception:data={}
                                return {'status':res.status_code,'payload':data}
                            return await asyncio.to_thread(call)
                        await page.expose_function('bridgeFetch',bridge)
                        js='<script>window.fetch=async(path,opts={})=>{const r=await window.bridgeFetch(path,opts);return {status:r.status,ok:r.status<400,json:async()=>r.payload};};</script>'
                        html=(ROOT/'app/static/index.html').read_text().replace('<head>','<head>'+js,1)
                        page.on('dialog',lambda d:asyncio.create_task(d.accept()))
                        await page.set_content(html,wait_until='load')
                        await page.locator('#atlasTokenField').fill(token)
                        await page.locator('#atlasConnect').click()
                        await page.wait_for_function("document.querySelector('#syncState')?.textContent.includes('Saved to database')",timeout=10000)
                        assert ('V'+app.version) in (await page.locator('.brandsub').inner_text()).upper()
                        await page.locator('.atlas-menu-button').filter(has_text='Monitoring').click()
                        await page.get_by_role('menuitem',name='Research monitors').click()
                        await page.get_by_text('RESEARCH MONITORING').wait_for(timeout=7000)
                        await page.get_by_role('button',name='Create monitor').click()
                        await page.get_by_text('wikipedia.org · dns-a').wait_for(timeout=7000)
                        await page.get_by_role('button',name='Check now').click()
                        await page.get_by_text('Last:',exact=False).first.wait_for(timeout=7000)
                        await page.screenshot(path=str(SCREEN),full_page=True)
                        with factory() as db:
                            row=db.query(ResearchMonitor).filter(ResearchMonitor.project_id==pid).one()
                            row.last_checked_at=monitoring.now()-timedelta(minutes=2)
                            db.commit()
                        await page.get_by_role('button',name='Check now').click()
                        await page.get_by_role('tab',name='Intelligence dashboard').click()
                        await page.wait_for_function("document.querySelector('#monBody')?.textContent?.includes('1 awaiting review')",timeout=10000)
                        assert await page.locator('#monBody .atlas-mon-high').count()==1
                        await page.get_by_text('DNS A records changed',exact=False).first.wait_for(timeout=7000)
                        await page.get_by_role('button',name='Review with note…').click()
                        await page.locator('#monBody textarea').fill('Checked removal; confirm independently before changing graph.')
                        await page.get_by_role('button',name='Save review').click()
                        await page.wait_for_function("document.querySelector('#monBody')?.textContent?.includes('0 awaiting review')",timeout=10000)
                        assert 'Review note: Checked removal' in await page.locator('#monBody').inner_text()
                        await page.get_by_role('button',name='Review history').click()
                        await page.get_by_text('Review timeline').wait_for(timeout=7000)
                        await page.locator('.atlas-mon-review-history').get_by_text('Note: Checked removal',exact=False).wait_for(timeout=7000)
                        await page.get_by_role('button',name='Capture evidence citation…').click()
                        await page.locator('.atlas-mon-evidence-form textarea').fill('Source-reported change; requires independent DNS confirmation.')
                        await page.get_by_role('button',name='Save evidence citation').click()
                        # Saving triggers an async monRefresh() that replaces #monBody.
                        # Opening the evidence panel before that refresh completes can
                        # remove the panel again and cause a spurious Playwright timeout.
                        await page.wait_for_function(
                            "document.querySelector('#monStatus')?.textContent?.includes('Evidence citation saved')",
                            timeout=10000)
                        citations=client.get(f'/api/projects/{pid}/monitoring/evidence',headers=headers).json()
                        assert len(citations)==1
                        assert citations[0]['snapshot']['sourceUrl'].startswith('https://dns.google/')
                        await page.get_by_role('button',name='Evidence citations').click()
                        await page.locator('.atlas-mon-evidence-history').get_by_text(
                            'Source: https://dns.google',exact=False).wait_for(timeout=10000)
                        await page.get_by_role('button',name='Reopen review').click()
                        await page.wait_for_function("document.querySelector('#monBody')?.textContent?.includes('1 awaiting review')",timeout=10000)
                        await page.screenshot(path=str(screenshot_target('atlas_v0313_monitoring_dashboard.png')),full_page=True)
                        await page.get_by_role('tab',name='Check history').click()
                        await page.get_by_text('CHANGED',exact=False).first.wait_for(timeout=7000)
                        assert client.get(f'/api/projects/{pid}',headers=headers).json()['version']==2
                        assert len(client.get(f'/api/projects/{pid}/monitor-notifications',headers=headers).json())==1
                        assert client.get(f'/api/projects/{pid}/monitoring/dashboard',headers=headers).json()['unreviewedCount']==1
                        await page.get_by_role('tab',name='Graph promotions').click()
                        await page.get_by_text('No evidence promotion proposals recorded.').wait_for(timeout=7000)
                        await page.get_by_role('tab',name='Operations & trends').click()
                        await page.get_by_text('Monitoring operations & reliability').wait_for(timeout=7000)
                        await page.get_by_text('Recurring changes · seven-day sample').wait_for(timeout=7000)
                        assert '1 configured' in await page.locator('#monBody').inner_text()
                        assert client.get(f'/api/projects/{pid}/monitoring/operations',headers=headers).json()['monitorCount']==1
                        await page.get_by_role('tab', name='Monitors').click()
                        labels = page.locator('#monBody .atlas-mon-toolbar label')

                        def monitor_field(text):
                            return labels.filter(has=page.get_by_text(text, exact=True)).locator('select')

                        entity = monitor_field('Saved entity')
                        provider = monitor_field('Public provider')
                        interval = monitor_field('Check interval')
                        await entity.select_option('d1')
                        await interval.select_option('60')
                        await entity.select_option('btc')
                        await provider.select_option('bitcoin-confirmed-address')
                        await expect(page.get_by_text('Use a Dataset labeled BTC', exact=False)).to_be_visible()
                        await expect(interval).to_have_value('1440')
                        await expect(interval.locator('option[value="60"]')).to_have_js_property('disabled', True)
                        await expect(interval.locator('option[value="360"]')).to_have_js_property('disabled', True)
                        await expect(interval.locator('option[value="1440"]')).to_have_js_property('disabled', False)
                        assert not errors,errors
                        await browser.close()
                        print('PASS Monitoring dashboard: high-priority change, review note, reopen, history, graph unchanged')
                        print('Screenshot:',SCREEN)
            finally:
                app.dependency_overrides.clear();engine.dispose()
    finally:
        monitoring.SessionLocal=old_sessions;monitoring.check_public_record=old_provider
        for key,val in previous.items():
            if val is None:os.environ.pop(key,None)
            else:os.environ[key]=val
if __name__=='__main__':asyncio.run(run())
