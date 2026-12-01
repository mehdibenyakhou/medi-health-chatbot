"""Browser tests for Midi Medical Chatbot, using Playwright.

Setup once:  pip install playwright && python -m playwright install chromium
Run:         python -m unittest tests/test_e2e.py -v
"""
import os
import re
import sys
import threading
import unittest

from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import app  # noqa: E402

NAME = "Midi Medical Chatbot"


class MidiBrowserTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = make_server("127.0.0.1", 0, app)
        cls.url = f"http://127.0.0.1:{cls.server.server_port}/"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.server.shutdown()

    def setUp(self):
        self.context = self.browser.new_context(viewport={"width": 1280, "height": 820})
        self.page = self.context.new_page()
        self.errors = []
        self.page.on("pageerror", lambda e: self.errors.append(str(e)))
        self.page.goto(self.url)

    def tearDown(self):
        self.context.close()
        self.assertEqual(self.errors, [], "JavaScript errors on the page")

    # ── helpers ──────────────────────────────────────────
    def begin(self, name="Sam"):
        p = self.page
        p.get_by_role("button", name="Start check").click()
        expect(p.locator(".msg.bot").filter(has_text="what's your name")).to_be_visible()
        p.get_by_role("textbox", name="Your answer").fill(name)
        p.get_by_role("textbox", name="Your answer").press("Enter")
        expect(p.locator(".msg.bot").filter(has_text="What symptoms do you have")).to_be_visible()
        expect(p.get_by_role("textbox", name="Your answer")).to_be_enabled()

    def add_symptom(self, text):
        box = self.page.get_by_role("textbox", name="Your answer")
        box.fill(text)
        expect(self.page.locator("#suggestions .chip").first).to_be_visible()
        box.press("Enter")

    # ── tests ────────────────────────────────────────────
    def test_welcome_screen_shows_the_name(self):
        p = self.page
        expect(p).to_have_title(NAME)
        expect(p.locator(".brand")).to_have_text(NAME)
        expect(p.get_by_role("heading", name="How are you feeling today?")).to_be_visible()
        expect(p.locator("#desk")).to_be_hidden()

    def test_full_check_gives_a_result_and_saves_history(self):
        p = self.page
        self.begin()
        self.add_symptom("skin rash")
        self.add_symptom("itch")
        expect(p.locator("#picked li")).to_have_count(2)
        p.get_by_role("button", name=re.compile(r"Continue with 2")).click()
        p.get_by_role("button", name="3 days").click()

        slip = p.locator(".slip")
        yes = p.locator(".choices button.yes:not([disabled])")
        for _ in range(13):
            yes.or_(slip).first.wait_for(timeout=15000)
            if slip.count():
                break
            yes.first.click()
        expect(slip).to_be_visible()
        expect(slip.locator("h3")).to_contain_text("Most likely:")
        expect(slip.get_by_role("button", name="Save as PDF")).to_be_visible()
        expect(p.locator("#ranking .bar")).not_to_have_count(0)

        p.reload()
        expect(p.locator("#history-list li")).to_have_count(1)

    def test_urgent_symptom_shows_an_emergency_warning(self):
        p = self.page
        self.begin("Ana")
        self.add_symptom("chest")
        expect(p.locator("#picked li.flag")).to_have_text(re.compile("Chest pain"))
        p.get_by_role("button", name=re.compile("Continue with 1")).click()
        expect(p.locator(".msg.urgent")).to_contain_text("call emergency services")

    def test_unknown_symptom_is_explained(self):
        p = self.page
        self.begin()
        p.get_by_role("textbox", name="Your answer").fill("zzzz")
        p.get_by_role("textbox", name="Your answer").press("Enter")
        expect(p.locator(".msg.bot").filter(has_text="isn't in Midi's symptom list")).to_be_visible()

    def test_phone_width_has_no_sideways_scroll(self):
        p = self.page
        p.set_viewport_size({"width": 390, "height": 844})
        p.reload()
        self.assertLessEqual(p.evaluate("document.documentElement.scrollWidth"), 390)
        self.begin()
        self.add_symptom("head")
        self.assertLessEqual(p.evaluate("document.documentElement.scrollWidth"), 390)


if __name__ == "__main__":
    unittest.main()
