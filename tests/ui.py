import asyncio, json, pathlib, sys
from playwright.async_api import async_playwright
ROOT = pathlib.Path(__file__).parent.parent; B = json.load(open(ROOT/'site/data/board.json')); NOW = json.load(open(ROOT/'tests/feed.json'))['now']/1000; OUT = pathlib.Path(sys.argv[1])
async def main():
  async with async_playwright() as p:
    b = await p.chromium.launch(); errs = []
    async def page(w, h, mob=False):
      c = await b.new_context(viewport=dict(width=w, height=h), device_scale_factor=2 if mob else 1, timezone_id='America/Chicago', has_touch=mob); g = await c.new_page(); g.on('pageerror', lambda e: errs.append(str(e))); g.on('console', lambda m: errs.append(m.text) if m.type == 'error' and 'ERR_' not in m.text else None)
      async def r(x): await x.fulfill(path=str(ROOT/'tests/face.png'))
      await c.route('**/a.espncdn.com/**', r); await g.clock.set_fixed_time(NOW); await g.goto('http://localhost:8123/'); await g.wait_for_selector('.potd'); return g
    g = await page(1360, 1000); await g.wait_for_timeout(300); await g.screenshot(path=OUT/'1.png'); print('POTD:', (await g.inner_text('.potd')).replace('\n', ' | ')[:600]); n = await g.locator('.bar + .list .prow').count(); ps = await g.locator('.bar + .list .pct').all_inner_texts(); v = [int(x.strip('~%')) for x in ps]; print('good', n, ps[:12]); assert v == sorted(v, reverse=True)
    for sp in ('NBA', 'NFL', 'NHL'): await g.click(f'.bar .seg >> text={sp}'); print(sp, await g.locator('.bar + .list .prow').count(), end=' '); await g.select_option('[aria-label=Show]', 'all'); print('all', await g.locator('.bar + .list .prow').count()); await g.locator('.bar + .list .open').first.click(); await g.wait_for_selector('.sheet .chart'); assert 'NaN' not in await g.inner_text('.sheet') and 'undefined' not in await g.inner_text('.sheet'); await g.keyboard.press('Escape'); await g.select_option('[aria-label=Show]', 'good')
    await g.click('.bar .seg >> text=All'); await g.click('nav >> text=Slips'); await g.wait_for_timeout(200); await g.screenshot(path=OUT/'2.png'); print('slips', await g.locator('.slip').count(), (await g.inner_text('.slip')).replace('\n', ' | ')); assert await g.locator('nav >> text=Entry').count() == 0; assert (await g.inner_text('.slip')).count('+') >= 2
    assert not await g.locator('nav >> text=Import').count(); await g.click('nav >> text=Ask'); await g.locator('.chips button').first.click(); print('ask:', (await g.locator('.panel').first.inner_text()).replace('\n', ' ')[:400]); await g.click('nav >> text=Record'); await g.wait_for_timeout(200); await g.screenshot(path=OUT/'3.png'); await g.locator('.panel .seg >> text=NHL').click(); print('nhl:', await g.locator('.big').last.inner_text()); await g.click('nav >> text=Alerts')
    m = await page(390, 844, True); await m.wait_for_timeout(300); await m.screenshot(path=OUT/'m1.png'); await m.locator('.bar').evaluate('e=>window.scrollTo(0,e.offsetTop-10)'); await m.wait_for_timeout(200); await m.screenshot(path=OUT/'m2.png'); await m.locator('.bar + .list .open').nth(1).click(); await m.wait_for_selector('.sheet'); await m.keyboard.press('Escape'); await m.click('nav >> text=Slips'); await m.wait_for_timeout(200); await m.screenshot(path=OUT/'m3.png')
    for q in ('Today','Slips','Ask','Alerts','Prices','Record'): await m.click(f'nav >> text={q}'); w = await m.evaluate('document.documentElement.scrollWidth'); assert w <= 390, (q, w)
    print('errors:', errs); await b.close()
asyncio.run(main())
