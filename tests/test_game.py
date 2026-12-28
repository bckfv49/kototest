"""End-to-end tests for Kototest.

Run from the project root:

    pip install pytest playwright fonttools brotli && playwright install chromium
    pytest tests

The tests start server.mjs on a free port, so Node.js must be installed.
"""
import os
import socket
import subprocess
import time
import urllib.request
from pathlib import Path

import pytest
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page, expect, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / 'dist'

# Shrink the random 1.5-5 s wake-up delay so rounds finish quickly.
FAST_TIMERS = """
const realSetTimeout = window.setTimeout;
window.setTimeout = (fn, ms, ...args) => realSetTimeout(fn, ms >= 1400 ? 60 : ms, ...args);
"""

# Start a round and tap `delay` ms after the wake-up frame is presented.
# For delay == 0 (anticipation), tap immediately before paint.
PLAY_AND_TAP = """
async (delay) => {
  const main = document.querySelector('main');
  const tap = () => main.dispatchEvent(
    new PointerEvent('pointerdown', {isPrimary: true, button: 0, bubbles: true}));
  await new Promise(resolve => {
    const mo = new MutationObserver(() => {
      if (main.dataset.state !== 'go') return;
      mo.disconnect();
      if (delay === 0) { tap(); resolve(); }
      else requestAnimationFrame(() => setTimeout(() => { tap(); resolve(); }, delay));
    });
    mo.observe(main, {attributes: true, attributeFilter: ['data-state']});
    document.querySelector('#play').click();
  });
  return main.dataset.state;
}
"""


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


@pytest.fixture(scope='session')
def base_url():
    port = free_port()
    proc = subprocess.Popen(
        ['node', 'server.mjs'], cwd=ROOT,
        env={**os.environ, 'PORT': str(port)},
        stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT,
    )
    url = f'http://127.0.0.1:{port}/'
    for _ in range(50):
        try:
            urllib.request.urlopen(url, timeout=1)
            break
        except OSError:
            time.sleep(0.1)
    else:
        proc.kill()
        raise RuntimeError('server.mjs did not start')
    yield url
    proc.terminate()
    proc.wait()


@pytest.fixture(scope='session')
def browser():
    with sync_playwright() as p:
        try:
            b = p.chromium.launch(channel='chrome', headless=True, chromium_sandbox=True)
        except PlaywrightError:  # Google Chrome is not installed; use bundled Chromium.
            b = p.chromium.launch(headless=True)
        yield b
        b.close()


@pytest.fixture
def page(browser, base_url):
    ctx = browser.new_context(viewport={'width': 390, 'height': 844}, has_touch=True,
                              service_workers='block')
    ctx.add_init_script(FAST_TIMERS)
    pg = ctx.new_page()
    errors = []
    pg.on('pageerror', lambda e: errors.append(str(e)))
    pg.on('console', lambda m: errors.append(m.text) if m.type == 'error' else None)
    pg.goto(base_url, wait_until='networkidle')
    yield pg
    ctx.close()
    assert not errors, f'Browser errors: {errors}'


def state(page: Page):
    return page.locator('main').get_attribute('data-state')


def play_and_tap(page: Page, delay_ms: int):
    return page.evaluate(PLAY_AND_TAP, delay_ms)


def false_start(page: Page):
    """Start a round and tap in the same tick, while the animal still sleeps."""
    return page.evaluate("""() => {
      const main = document.querySelector('main');
      document.querySelector('#play').click();
      main.dispatchEvent(new PointerEvent('pointerdown', {isPrimary: true, button: 0, bubbles: true}));
      return main.dataset.state;
    }""")


def test_server_serves_every_dist_file(base_url):
    for path in DIST.iterdir():
        with urllib.request.urlopen(base_url + path.name) as r:
            assert r.status == 200, path.name
            assert r.read() == path.read_bytes(), path.name
    req = urllib.request.Request(base_url + 'nunito.woff2', method='HEAD')
    with urllib.request.urlopen(req) as r:
        assert r.headers['Content-Type'] == 'font/woff2'
        assert r.read() == b''


def test_font_covers_every_character_on_the_page():
    pytest.importorskip('brotli')
    from fontTools.ttLib import TTFont
    cmap = TTFont(DIST / 'nunito.woff2').getBestCmap()
    text = (DIST / 'index.html').read_text(encoding='utf-8')
    missing = sorted({c for c in text if ord(c) > 127 and ord(c) not in cmap})
    assert not missing, f'Glyphs missing from nunito.woff2: {missing}'


def test_false_start_then_valid_round_sets_record(page):
    assert false_start(page) == 'early'
    expect(page.locator('h1')).to_have_text('Рано!')

    assert play_and_tap(page, 180) == 'result'
    best = int(page.evaluate("localStorage.getItem('kototest.best')"))
    assert 165 <= best <= 260
    expect(page.locator('#best')).to_have_text(f'Рекорд: {best} мс')
    expect(page.locator('#share')).to_be_visible()


def test_active_round_disables_scroll_gestures(page):
    page.click('#play')
    assert page.evaluate("getComputedStyle(document.querySelector('main')).touchAction") == 'none'


def test_reaction_faster_than_100ms_is_a_false_start(page):
    assert play_and_tap(page, 0) == 'early'
    expect(page.locator('h1')).to_have_text('Слишком быстро!')
    assert page.evaluate("localStorage.getItem('kototest.best')") is None


def test_impossible_stored_record_is_ignored(page):
    page.evaluate("localStorage.setItem('kototest.best', '42')")
    page.reload(wait_until='networkidle')
    expect(page.locator('#best')).to_have_text('Рекорд: —')


def test_reaction_tap_does_not_switch_animal(page):
    page.click('[data-animal=cat]')
    page.click('#play')
    page.wait_for_selector('main[data-state=go]')
    page.wait_for_timeout(150)
    # Where the hippo button appears once the round ends.
    page.locator('main').tap(position={'x': 236, 'y': 270})
    assert state(page) == 'result'
    expect(page.locator('[data-animal=cat]')).to_have_attribute('aria-pressed', 'true')


def test_series_survives_retapping_mode_and_ends_with_summary(page):
    page.click('[data-mode=series]')
    assert false_start(page) == 'early'

    for rnd in range(1, 6):
        assert play_and_tap(page, 150) in ('result', 'summary')
        if rnd == 2:
            page.click('[data-mode=series]')  # must not wipe progress
            expect(page.locator('#series-dots .dot.done')).to_have_count(2)

    assert state(page) == 'summary'
    expect(page.locator('.summary-chip')).to_have_count(5)
    expect(page.locator('#summary-meta')).to_contain_text('Фальстартов: 1')
    assert int(page.evaluate("localStorage.getItem('kototest.seriesBest')")) >= 130
    page.click('[data-mode=series]')
    expect(page.locator('.picker')).to_be_visible(timeout=1000)


def test_settings_persist(page):
    page.click('#sound')
    page.click('#theme')
    page.click('[data-animal=rabbit]')
    theme = page.evaluate('document.documentElement.dataset.theme')
    page.reload(wait_until='networkidle')
    expect(page.locator('#sound')).to_have_attribute('aria-pressed', 'false')
    expect(page.locator('[data-animal=rabbit]')).to_have_attribute('aria-pressed', 'true')
    assert page.evaluate('document.documentElement.dataset.theme') == theme


def test_works_offline_and_license_page_does_not_replace_game(browser, base_url):
    ctx = browser.new_context(viewport={'width': 390, 'height': 844})
    pg = ctx.new_page()
    pg.goto(base_url + 'OFL.txt')
    pg.evaluate("caches.open('another-game-v1').then(() => true)")
    pg.goto(base_url, wait_until='networkidle')
    pg.evaluate('navigator.serviceWorker.ready')
    pg.reload(wait_until='networkidle')
    assert pg.evaluate('Boolean(navigator.serviceWorker.controller)')

    # Opening another page used to overwrite the cached game shell.
    pg.goto(base_url + 'OFL.txt', wait_until='networkidle')
    ctx.set_offline(True)
    pg.goto(base_url, wait_until='domcontentloaded')
    expect(pg.locator('#play')).to_be_visible()
    loaded = pg.evaluate("""async () => {
      await document.fonts.ready;
      return [...document.fonts].some(f => f.family === 'Nunito' && f.status === 'loaded');
    }""")
    assert loaded
    assert pg.evaluate("caches.has('another-game-v1')")
    ctx.close()


def test_wake_clock_does_not_restart_on_next_frame(page):
    elapsed = page.evaluate("""() => new Promise(resolve => {
      const main = document.querySelector('main');
      const observer = new MutationObserver(() => {
        if (main.dataset.state !== 'go') return;
        observer.disconnect();
        const signal = startTime;
        requestAnimationFrame(() => resolve(startTime - signal));
      });
      observer.observe(main, {attributes: true, attributeFilter: ['data-state']});
      document.querySelector('#play').click();
    })""")
    assert elapsed == 0


@pytest.mark.parametrize('width,height,top,bottom', [
    (320, 568, 0, 0), (393, 730, 59, 34), (393, 852, 59, 34),
    (568, 320, 0, 0), (844, 390, 0, 21),
])
def test_mobile_layout(page, width, height, top, bottom):
    page.set_viewport_size({'width': width, 'height': height})
    page.emulate_media(reduced_motion='reduce')
    if top:
        page.add_style_tag(content=f':root{{--top-pad:{top}px}}')
    if bottom:
        page.add_style_tag(content=f':root{{--bottom-pad:{bottom}px}}')
    page.evaluate("""() => {
        recent.push(245, 287);
        best = 245;
        updateStats();
    }""")
    mode = page.locator('.mode').bounding_box()
    assert mode['y'] + mode['height'] <= height - bottom
    page.click('[data-mode=series]')
    header = page.locator('header').bounding_box()
    copy = page.locator('.copy').bounding_box()
    assert header['y'] + header['height'] <= copy['y']
    assert copy['y'] + copy['height'] + 4 <= page.locator('.picker').bounding_box()['y']
    page.evaluate("""() => {
        series.times = [250, 327, 1256, 312, 275];
        renderSummaryCard(484, 250, 0);
        show('summary', '484 мс', 'Новый рекорд серии!');
    }""")
    assert page.locator('.summary-chips, .summary-chip').evaluate_all(
        'els => els.length === 6 && els.every(el => el.scrollWidth <= el.clientWidth + 1)'
    )
