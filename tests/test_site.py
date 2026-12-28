"""AGLM site checks. Web3Forms is always mocked: nothing here sends a real lead.
Run: python tests/test_site.py [chromium|webkit|firefox ...]"""
import base64, glob, hashlib, json, os, re, sys, threading
from playwright.sync_api import sync_playwright
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import serve

SITE = serve.SITE
API = 'https://api.web3forms.com/submit'
FORM_PAGES = {'/': ('Homepage', ''), '/residential': ('Residential', ''), '/contact': ('Contact', ''),
              '/driveways': ('Driveways', 'Driveway'), '/septic': ('Septic', 'Septic system'),
              '/drainage': ('Drainage', 'Drainage'), '/grading': ('Grading', ''),
              '/land-clearing': ('Land Clearing', 'Land clearing'), '/excavation': ('Excavation', '')}
PRIVATE = ['Test Person', '8285550100', 'test@example.com', 'Private note']
fails, passed = [], 0

def check(ok, what):
    global passed
    if ok: passed += 1
    else:
        fails.append(what); print('  FAIL', what)

def files():
    fs = glob.glob(SITE + '/*.html') + glob.glob(SITE + '/locations/*.html')
    return {os.path.relpath(f, SITE).replace('\\', '/'): open(f, encoding='utf-8').read() for f in fs}

def static():
    F = files()
    heads = open(SITE + '/_headers', encoding='utf-8').read()
    ids = {p: set(re.findall(r'\bid="([^"]+)"', t)) for p, t in F.items()}
    def target(url):
        url = url.strip('/')
        for c in ([url + '.html', url + '/index.html'] if url else ['index.html']):
            if c in F: return c
    titles = []
    for p, t in F.items():
        text = re.sub(r'<script.*?</script>|<!--.*?-->', '', t, flags=re.S)
        check('\u2014' not in t and '&mdash;' not in t, f'{p}: em dash')
        check(not re.search(r'TODO|TBD|FIXME|XXXX|lorem|coming soon|\[insert|\[FILL', text, re.I), f'{p}: placeholder')
        check('aggregateRating' not in t and 'HomeAdvisor' not in t, f'{p}: rating markup or HomeAdvisor')
        check('Prices Creek' not in t and '1.5M' not in t and '1,500,000' not in t, f'{p}: private fact')
        check(len(re.findall(r'<h1[ >]', t)) == 1, f'{p}: one h1')
        titles.append(re.search(r'<title>(.*?)</title>', t).group(1))
        for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', t, re.S): json.loads(block)
        for s in re.findall(r'<script>(.*?)</script>', t, re.S):
            h = base64.b64encode(hashlib.sha256(s.encode()).digest()).decode()
            check(h in heads, f'{p}: gtag hash matches _headers')
        dup = [i for i in re.findall(r'\bid="([^"]+)"', t)]
        check(len(dup) == len(set(dup)), f'{p}: duplicate ids')
        for href in re.findall(r'href="([^"]+)"', t):
            if re.match(r'(https?:|tel:|mailto:|data:)', href): continue
            path, _, frag = href.partition('#')
            if re.search(r'\.\w{2,4}$', path):
                base = SITE if path.startswith('/') else os.path.dirname(os.path.join(SITE, p))
                check(os.path.exists(os.path.join(base, path.lstrip('/'))), f'{p}: broken file {href}')
                continue
            tgt = p if not path else target(path)
            check(tgt is not None, f'{p}: broken link {href}')
            if frag and tgt: check(frag in ids[tgt], f'{p}: missing anchor {href}')
        for src in re.findall(r'src="([^":]+)"', t) + re.findall(r"url\('([^']+)'\)", t):
            check(os.path.exists(os.path.join(os.path.dirname(os.path.join(SITE, p)), src)), f'{p}: missing {src}')
        if '<nav class="nav-links"' in t:
            check(t.count('href="/residential"') >= 2, f'{p}: residential in nav and footer')
        # same button twice in back-to-back sections
        main = re.search(r'<main.*?</main>', text, re.S).group(0) if '<main' in text else ''
        prev = set()
        for sec in re.findall(r'<section.*?</section>', main, re.S):
            cur = {re.sub(r'<.*?>', '', b).strip() for b in re.findall(r'class="btn [^"]*"[^>]*>(.*?)</(?:a|button)>', sec, re.S)}
            check(not (cur & prev), f'{p}: repeated button {cur & prev}')
            prev = cur
    check(len(titles) == len(set(titles)), 'unique titles')
    check('https://www.aglmnc.com/residential</loc>' in open(SITE + '/sitemap.xml').read(), 'residential in sitemap')

def fill(pg, job=None):
    pg.fill('#name', PRIVATE[0]); pg.fill('#phone', PRIVATE[1]); pg.fill('#email', PRIVATE[2])
    pg.fill('#location', 'Yancey County'); pg.fill('#message', PRIVATE[3])
    if job: pg.select_option('#workType', label=job)

def leads(pg):
    return pg.evaluate("(window.dataLayer||[]).map(a=>Array.from(a)).filter(a=>a[0]==='event'&&a[1]==='generate_lead').map(a=>a[2])")

def page(b, url, handler=None, **ctx):
    c = b.new_context(**ctx); pg = c.new_page()
    pg.errs = []
    pg.on('pageerror', lambda e: pg.errs.append(str(e)))
    pg.on('console', lambda m: pg.errs.append(m.text) if m.type == 'error' and 'Content Security' in m.text else None)
    sent = []
    def h(route):
        if route.request.method == 'OPTIONS':
            return route.fulfill(status=204, headers={'Access-Control-Allow-Origin': '*', 'Access-Control-Allow-Headers': '*'})
        sent.append(route.request.post_data); (handler or (lambda r: r.abort()))(route)
    c.route(re.compile(r'googletagmanager|google-analytics|google\.com|gstatic|googleapis'), lambda r: r.abort())
    c.route(API, h)
    pg.goto(url, wait_until='load')
    return c, pg, sent

def reply(status, body):
    return lambda r: r.fulfill(status=status, body=body, headers={'Access-Control-Allow-Origin': '*', 'Content-Type': 'application/json'})

def browser(b, name, base):
    phone = dict(viewport={'width': 390, 'height': 844}, has_touch=True)
    OK = reply(200, '{"success":true}')
    for path, (label, pre) in FORM_PAGES.items():
        n = f'{name} {path}'
        # confirmed send
        c, pg, sent = page(b, base + path, OK, **phone)
        check(pg.input_value('#workType') == pre, f'{n}: preselected job')
        for i in ['name', 'phone', 'workType', 'location']: check(pg.eval_on_selector('#' + i, 'e=>e.required'), f'{n}: {i} required')
        for i in ['email', 'message', 'company']: check(not pg.eval_on_selector('#' + i, 'e=>e.required'), f'{n}: {i} optional')
        check(pg.evaluate("[...document.querySelectorAll('.form-field input,.form-field select,.form-field textarea')].every(e=>e.labels.length&&parseFloat(getComputedStyle(e).fontSize)>=16)"), f'{n}: labels and 16px')
        pg.click('.estimate-form button[type=submit]')
        check(not sent, f'{n}: empty form is not sent')
        check(not pg.is_visible('#company'), f'{n}: company hidden')
        fill(pg, 'Commercial or public project'); check(pg.is_visible('#company'), f'{n}: company shows for commercial')
        pg.fill('#company', 'Acme'); pg.select_option('#workType', label='House pad')
        check(not pg.is_visible('#company'), f'{n}: company hides again')
        pg.dblclick('.estimate-form button[type=submit]')
        pg.wait_for_selector('.form-success.show', timeout=5000)
        check(len(sent) == 1, f'{n}: one send ({len(sent)})')
        body = json.loads(sent[0])
        check(body.get('page') == label and body.get('type_of_work') == 'House pad' and 'company' not in body and body.get('access_key', '').startswith('361ae28f'), f'{n}: payload {body}')
        check(leads(pg) == [{'page': label, 'job_type': 'House pad'}], f'{n}: one clean lead {leads(pg)}')
        dl = pg.evaluate("JSON.stringify((window.dataLayer||[]).map(a=>Array.from(a)))")
        check(not any(x in dl for x in PRIVATE), f'{n}: no personal data in GA4')
        check(not pg.errs, f'{n}: errors {pg.errs}'); c.close()
        # every way a send can fail
        for why, h in {'offline': lambda r: r.abort(), '500': reply(500, '{"success":false}'), '200 but not confirmed': reply(200, '{"success":false}'),
                       '200 not json': reply(200, '<html>'), '429': reply(429, '{}')}.items():
            c, pg, sent = page(b, base + path, h, **phone); fill(pg, 'Drainage')
            pg.click('.estimate-form button[type=submit]'); pg.wait_for_selector('.form-error.show', timeout=5000)
            check('(828) 284-6182' in pg.inner_text('.form-error') and not pg.is_visible('.form-success') and leads(pg) == []
                  and pg.is_enabled('.estimate-form button[type=submit]') and pg.input_value('#name') == PRIVATE[0], f'{n}: {why}')
            c.close()
        # honeypots
        for js in ["document.querySelector('[name=bot-field]').value='x'", "document.querySelector('[name=botcheck]').checked=true"]:
            c, pg, sent = page(b, base + path, OK, **phone); fill(pg, 'Drainage'); pg.evaluate(js)
            pg.click('.estimate-form button[type=submit]'); pg.wait_for_selector('.form-error.show')
            check(not sent and leads(pg) == [] and not pg.is_visible('.form-success'), f'{n}: honeypot'); c.close()
        # JavaScript off
        c, pg, sent = page(b, base + path, lambda r: r.fulfill(status=200, body='posted'), java_script_enabled=False, **phone)
        check(pg.is_visible('.estimate-form'), f'{n}: no-JS form visible')
        # Playwright cannot read styles with JS off in every engine, so compare pixels-free state by locator
        check(not pg.locator('#company').is_visible(), f'{n}: no-JS company hidden')
        fill(pg, 'Commercial or public project')
        check(pg.locator('#company').is_visible(), f'{n}: no-JS company shows')
        pg.click('.estimate-form button[type=submit]'); pg.wait_for_url(API)
        check(len(sent) == 1 and 'redirect=https' in sent[0] and 'type_of_work=Commercial' in sent[0], f'{n}: no-JS post'); c.close()
    # thank-you never counts a lead
    c, pg, _ = page(b, base + '/thank-you'); check(leads(pg) == [], f'{name}: thank-you no lead'); c.close()
    # layout on every page
    urls = ['/' + p.replace('index.html', '').replace('.html', '') for p in files() if 'preview' not in p]
    # every width in Chromium; phone and desktop in the slower engines
    for w in ((320, 390, 430, 768, 870, 1024, 1140, 1366) if name == 'chromium' else (390, 1366)):
        c, pg, _ = page(b, base + '/', viewport={'width': w, 'height': 844})
        for u in urls:
            pg.goto(base + u.rstrip('/') if u != '/' else base + '/', wait_until='domcontentloaded')
            check(pg.evaluate("document.documentElement.scrollWidth<=document.documentElement.clientWidth"), f'{name} {u} {w}: page overflow')
            bad = pg.evaluate("""()=>{const W=innerWidth;return [...document.querySelectorAll('.btn,.nav-inner>*,.nav-links a,h1,h2,h3,.form-field input,.form-field select')]
              .filter(e=>e.offsetParent&&!e.closest('.nav-links')||(W>860&&e.closest('.nav-links')&&e.offsetParent))
              .filter(e=>{const r=e.getBoundingClientRect();return r.right>W+1||r.left<-1||(e.closest('.nav-links')&&r.height>40)}).map(e=>e.textContent.trim().slice(0,30))}""")
            check(not bad, f'{name} {u} {w}: off screen or wrapped {bad}')
        c.close()
    # first phone screen
    for h in (667, 844):
        c, pg, _ = page(b, base + '/', viewport={'width': 390, 'height': h})
        for sel in ['.hero h1', '.hero a[href="#estimate"]', '.hero a[href^="tel:"]']:
            r = pg.locator(sel).bounding_box()
            check(r['y'] + r['height'] <= h - 54, f'{name} home {h}: {sel} on first screen ({r["y"] + r["height"]:.0f})')
        c.close()
    # phone menu and skip link with real taps and keys
    c, pg, _ = page(b, base + '/', **phone)
    pg.tap('.nav-toggle'); pg.wait_for_timeout(350); pg.tap('.nav-links a[href="/residential"]'); pg.wait_for_url('**/residential')
    pg.tap('.hero-actions a[href="#estimate"]'); pg.wait_for_timeout(900)
    check(abs(pg.locator('#estimate').bounding_box()['y'] - 72) < 40, f'{name}: button scrolls to form')
    c.close()
    # keyboard only: from the hero button into the form and out again
    c, pg, sent = page(b, base + '/septic', OK, viewport={'width': 1366, 'height': 800})
    pg.focus('.hero-actions a[href="#estimate"]'); pg.keyboard.press('Enter'); pg.wait_for_timeout(700)
    order = []
    for _ in range(7):
        pg.keyboard.press('Tab'); order.append(pg.evaluate("document.activeElement.id||document.activeElement.type||document.activeElement.tagName"))
    if name != 'webkit': check(order == ['name', 'phone', 'workType', 'location', 'email', 'message', 'submit'], f'{name}: tab order {order}')
    pg.focus('#name'); fill(pg); pg.focus('.estimate-form button'); pg.keyboard.press('Enter'); pg.wait_for_selector('.form-success.show')
    check(pg.evaluate("document.activeElement.classList.contains('form-success')"), f'{name}: focus on success'); c.close()

if __name__ == '__main__':
    static(); print('static done', passed, 'passed', len(fails), 'failed')
    srv = serve.make(); threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f'http://localhost:{srv.server_port}'
    with sync_playwright() as p:
        for name in sys.argv[1:] or ['chromium', 'webkit']:
            b = getattr(p, name).launch(); browser(b, name, base); b.close(); print(name, 'done')
    print(f'{passed} passed, {len(fails)} failed'); sys.exit(bool(fails))
