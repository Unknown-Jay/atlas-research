"""Browser-only public login surface test; requires a running Atlas in users mode.

No credentials, mutations, or external services are used.
"""
import asyncio
import os
import shutil

from playwright.async_api import async_playwright


async def run():
    root = os.getenv('ATLAS_TEST_BASE_URL', 'http://127.0.0.1:8000').rstrip('/')
    executable = os.getenv('ATLAS_TEST_CHROMIUM') or shutil.which('chromium')
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True, args=['--no-sandbox', '--disable-dev-shm-usage'],
                                           **({'executable_path': executable} if executable else {}))
        try:
            page = await browser.new_page(viewport={'width': 1440, 'height': 900})
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            await page.goto(root + '/', wait_until='load')
            assert page.url.rstrip('/').endswith('/login'), (
                'The app shell was exposed to a guest. Configure ATLAS_ACCESS_MODE=users.', page.url)
            await page.get_by_role('heading', name='Welcome back.').wait_for()
            assert await page.locator('#login-form').is_visible()
            assert await page.locator('#atlas-data-zaps').count() == 0
            assert await page.locator('.atlas-map').count() == 1
            assert await page.locator('.atlas-map').evaluate(
                '(map) => getComputedStyle(map).backgroundImage.includes("/login/network.webp")')
            routes = page.locator('.atlas-map-routes path')
            assert await routes.count() == 16
            assert await routes.first.evaluate('(path) => getComputedStyle(path).animationName') == 'atlas-route-pulse'
            await page.emulate_media(reduced_motion='reduce')
            assert await routes.first.evaluate('(path) => getComputedStyle(path).animationName') == 'none'
            assert await page.locator('#serverProjects').count() == 0
            assert await page.locator('#atlasOwnerAdmin').count() == 0
            initial_transform = await page.locator('.atlas-map').evaluate(
                '(element) => getComputedStyle(element).transform')
            await page.mouse.move(900, 420)
            assert await page.locator('.atlas-map').evaluate(
                '(element) => getComputedStyle(element).transform') == initial_transform
            await page.goto(root + '/admin', wait_until='load')
            assert page.url.rstrip('/').endswith('/login'), page.url
            for width, height in ((1920, 750), (1440, 900), (768, 1024), (390, 800)):
                await page.set_viewport_size({'width': width, 'height': height})
                card = await page.locator('.login-card').bounding_box()
                art = await page.locator('.atlas-map').bounding_box()
                overlay = await page.locator('.atlas-map-routes').bounding_box()
                assert card and art and overlay
                assert abs(card['x'] + card['width'] / 2 - width / 2) < 2, card
                assert abs(art['x'] + art['width'] * .415 - width / 2) < 2, art
                assert art['x'] <= 1 and art['x'] + art['width'] >= width - 1, art
                assert art['y'] <= 1 and art['y'] + art['height'] >= height - 1, art
                assert all(abs(art[key] - overlay[key]) < 1 for key in art), (art, overlay)
            assert not await page.locator('.hud-left').is_visible()
            await page.get_by_label('Username').fill('example-analyst')
            assert await page.get_by_label('Username').input_value() == 'example-analyst'
            assert not errors, errors
            print('PASS login screen: guest redirect, private owner screen, responsive login, no script errors')
        finally:
            await browser.close()


if __name__ == '__main__':
    asyncio.run(run())
