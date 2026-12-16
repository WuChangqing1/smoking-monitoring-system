"""Run against a local course package or the deployed course URL."""
from pathlib import Path
from playwright.sync_api import sync_playwright
import csv,sys,time

base=sys.argv[1] if len(sys.argv)>1 else 'http://127.0.0.1:18084/'
live=':18083' in base
out=Path(sys.argv[2]) if len(sys.argv)>2 else Path('results')
out.mkdir(exist_ok=True)
with sync_playwright() as pw:
    b=pw.chromium.launch(channel='chrome')
    page=b.new_page(viewport={'width':1500,'height':990})
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto(base+'#/overview',wait_until='domcontentloaded')
    page.locator('[title="网络通信"]').wait_for()
    page.wait_for_timeout(1300)
    page.screenshot(path=out/'overview.png')
    page.locator('[title="网络通信"]').click()
    page.get_by_text('主机实测' if live else '实验回放',exact=True).wait_for(timeout=10000)
    page.wait_for_timeout(9500)
    print('source',page.locator('.nm-flow').inner_text())
    assert page.locator('.nm canvas').count()==2
    page.get_by_text('近 1 分钟',exact=True).click()
    page.get_by_text('近 5 分钟',exact=True).click()
    page.screenshot(path=out/'network.png')
    page.get_by_text('暂停刷新',exact=True).click()
    for title,name in [('导出请求','http'),('导出主机','tcp')]:
        with page.expect_download() as d:
            page.get_by_text(title,exact=True).click()
        d.value.save_as(out/(name+'.csv'))
        data=list(csv.DictReader((out/(name+'.csv')).open()))
        assert len(data)>2
        print(name,len(data))
    page.get_by_text('继续刷新',exact=True).click()
    page.get_by_text('开始测试',exact=True).click()
    page.wait_for_function('document.querySelector(" .nm-media video").currentTime>0',timeout=12000)
    print(page.locator('.nm-media').inner_text())
    page.screenshot(path=out/'media.png')
    assert page.locator('video').last.evaluate('v=>v.currentTime>0')
    for width in [768,640,390,320]:
        page.set_viewport_size(dict(width=width,height=850))
        page.evaluate("document.querySelector('.workspace').scrollTop=0")
        page.wait_for_timeout(250)
        page.screenshot(path=out/f'mobile{width}.png')
        assert page.evaluate("['.workspace','.nm','body'].every(s=>{const e=document.querySelector(s);return e.scrollWidth<=e.clientWidth+1})"),width
    if not live:
        page.route('**/api/system/status',lambda r:r.fulfill(status=503,body='offline'))
        page.wait_for_timeout(2100)
        assert 'HTTP 503' in page.locator('.nm').inner_text()
        page.unroute('**/api/system/status')
        print('PASS simulated HTTP 503')
    assert not errors,errors
    print('PASS navigation, charts, CSV, playback and responsive widths')
    b.close()

