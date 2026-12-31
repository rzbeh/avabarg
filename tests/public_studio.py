"""Cloud smoke test. No account, cookies or real microphone. Only the public prompt."""
from pathlib import Path
from tempfile import TemporaryDirectory
import wave

from playwright.sync_api import sync_playwright

from avabarg.studio.audio import pack


with sync_playwright() as playwright, TemporaryDirectory() as tmp:
    sample = Path(tmp) / "reference.wav"
    sample.write_bytes(pack(Path("docs/prompt.pcm").read_bytes()))
    browser = playwright.chromium.launch(args=[
        "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream",
        f"--use-file-for-fake-audio-capture={sample}",
    ])
    context = browser.new_context()
    assert not context.cookies()
    page = context.new_page()
    page.on("pageerror", lambda exc: print("Browser error", type(exc).__name__))
    page.goto("https://avabarg.streamlit.app/", wait_until="domcontentloaded", timeout=90000)
    print("Initial page", page.title()[:90])
    for _ in range(90):
        studio = next((f for f in page.frames if "/component/" in f.url and "avabarg" in f.url), None)
        if studio:
            break
        page.wait_for_timeout(1000)
    assert studio, f"Studio component did not open. Page: {page.title()[:90]}"
    studio.locator("#play").wait_for(state="visible")
    print("Public recorder opened")
    print("Microphone permitted by frame policy:", studio.evaluate(
        "() => document.featurePolicy.allowsFeature('microphone')"))
    studio.locator("#record").click()
    studio.locator("#capture:visible, #error:visible").wait_for(timeout=15000)
    microphone = studio.locator("#capture").is_visible()
    if microphone:
        page.wait_for_timeout(3300)
        studio.locator("#stop").click()
        studio.locator("#review").wait_for(state="visible", timeout=20000)
        studio.locator("#review [data-reset]").click()
        print("Simulated microphone recording and reset passed")
    else:
        print("Microphone unavailable", studio.locator("#error").inner_text())
    studio.locator("#upload").set_input_files(str(sample))
    studio.locator("#submit").click()
    studio.locator("#working").wait_for(state="visible")
    print("Submitted public reference")
    studio.locator("#done:visible, #error:visible").wait_for(timeout=420000)
    assert studio.locator("#done").is_visible(), studio.locator("#error").inner_text()
    print("Transcript:", studio.locator("#transcript").text_content())
    studio.locator("#play").click()
    studio.wait_for_function("document.getElementById('player').currentTime > 0.15", timeout=10000)
    print("Playback advanced")
    with page.expect_download(timeout=25000) as event:
        studio.locator("#download").click()
    path = Path(tmp) / "synthetic.wav"
    event.value.save_as(path)
    with wave.open(str(path)) as f:
        assert f.getparams()[:3] == (1, 2, 24000)
        print("Downloaded WAV in seconds", f.getnframes()/f.getframerate())
        assert 0.5 < f.getnframes()/24000 < 15
    browser.close()
    assert microphone, "Browser microphone unavailable in hosted component"
