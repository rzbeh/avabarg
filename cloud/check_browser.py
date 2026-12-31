"""End-to-end test for the Community Cloud adapter, using only the public prompt."""
from pathlib import Path
from tempfile import TemporaryDirectory
import wave

from playwright.sync_api import sync_playwright
from avabarg.studio.audio import pack


with sync_playwright() as pw, TemporaryDirectory() as tmp:
    browser = pw.chromium.launch()
    page = browser.new_page()
    page.on("pageerror", lambda exc: print(str(exc)[:140]))
    page.goto("http://127.0.0.1:8511/")
    frame = page.frame_locator('iframe[title*="avabarg"]')
    frame.locator("#play").wait_for(state="visible")
    frame.locator("#upload").set_input_files({
        "name": "sample.wav", "mimeType": "audio/wav",
        "buffer": pack(Path("docs/prompt.pcm").read_bytes())})
    frame.locator("#submit").click()
    frame.locator("#working").wait_for(state="visible")
    frame.locator("#done:visible, #error:visible").wait_for(state="visible", timeout=480000)
    assert frame.locator("#done").is_visible(), frame.locator("#error").inner_text()
    print("Recognized sample:", frame.locator("#transcript").text_content())
    frame.locator("#play").click()
    frame.locator('#play[aria-label="مکث"]').wait_for(state="visible")
    frame.locator("#original").click()
    frame.locator("#clone").click()
    with page.expect_download() as download:
        frame.locator("#download").click()
    target = Path(tmp)/"result.wav"
    download.value.save_as(target)
    with wave.open(str(target)) as f:
        print("Synthetic output seconds:", f.getnframes()/f.getframerate())
        assert f.getparams()[:3] == (1, 2, 24000)
        assert 0.5 < f.getnframes()/24000 < 15
    browser.close()
