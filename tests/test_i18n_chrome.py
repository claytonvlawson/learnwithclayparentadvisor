"""Chrome that reads as English under a foreign language.

Three surfaces are built outside the normal translation pass and stayed English
after a switch: the language picker itself (repainted before the language
actually changed, so it snapped back and sat there reading "English"), the
screen-name dropdown (built at click time and never translated), and the tab
title (not part of the body walk). A translator sees the first one immediately,
which is why it is the one that matters most.
"""
from conftest import sign_on, wait_for_text_change

NATIVE = {"es": "Español", "ko": "한국어", "ar": "العربية"}


def test_the_picker_shows_the_language_that_is_selected(app_page):
    for code, native in NATIVE.items():
        app_page.select_option("#langPickSignon", code)
        app_page.wait_for_timeout(900)
        shown = app_page.eval_on_selector(
            "#langPickSignon", "e => e.value + '/' + e.selectedOptions[0].textContent")
        assert shown == code + "/" + native


def test_the_buddy_list_picker_follows_a_switch(app_page):
    app_page.select_option("#langPickSignon", "ko")
    sign_on(app_page)
    assert app_page.input_value("#langPickBuddy") == "ko"
    assert app_page.eval_on_selector(
        "#langPickBuddy", "e => e.selectedOptions[0].textContent") == "한국어"


def test_the_tab_title_follows_the_language(app_page):
    original = app_page.title()
    app_page.select_option("#langPickSignon", "es")
    wait_for_text_change(app_page, "#signonTitle", "Sign On")
    assert app_page.title() != original
    app_page.select_option("#langPickSignon", "en")
    app_page.wait_for_timeout(600)
    assert app_page.title() == original


def test_the_screen_name_dropdown_is_translated(app_page):
    app_page.select_option("#langPickSignon", "es")
    sign_on(app_page)
    app_page.click("#snPick")
    app_page.wait_for_selector(".dropdown.open", state="visible", timeout=5000)
    labels = app_page.eval_on_selector_all(
        ".dropdown.open button", "els => els.map(e => e.textContent)")
    assert "Parent" not in labels and "Family" not in labels
    assert labels[-1] == "Cambiar nombre de usuario..."


def test_preferences_opens_on_the_current_language(app_page):
    app_page.select_option("#langPickSignon", "ko")
    sign_on(app_page)
    app_page.click("#setupBtn")
    app_page.wait_for_selector("#prefLang", state="visible", timeout=5000)
    assert app_page.input_value("#prefLang") == "ko"

# The four buddy entries are AIM screen handles, and they used to be English
# words in every language: the buddy list, the window titles, the button that
# opens the chat, and the speaker name inside the transcript.
KO_NAMES = {"advisor": "보관소 상담원", "howto": "작동 방식",
            "call": "상담 예약", "live": "실시간 도우미"}


def test_the_buddy_names_follow_the_language(app_page):
    app_page.select_option("#langPickSignon", "ko")
    sign_on(app_page)
    names = app_page.eval_on_selector_all(
        ".sn-name", "els => els.map(e => e.textContent.trim())")
    assert names == [KO_NAMES[k] for k in ("advisor", "howto", "call", "live")]
    assert app_page.inner_text("#imwin .tb-title").startswith(KO_NAMES["advisor"])
    assert KO_NAMES["advisor"] in app_page.inner_text("#hwIM")


def test_switching_back_restores_the_english_screen_names(app_page):
    app_page.select_option("#langPickSignon", "ko")
    sign_on(app_page)
    app_page.select_option("#langPickBuddy", "en")
    app_page.wait_for_timeout(800)
    names = app_page.eval_on_selector_all(
        ".sn-name", "els => els.map(e => e.textContent.trim())")
    assert names == ["VaultAdvisor", "HowItWorks", "ScopingCall", "LiveAssistant"]


def test_the_transcript_speaker_and_timestamp_follow_the_language(app_page):
    app_page.select_option("#langPickSignon", "ko")
    sign_on(app_page)
    who = app_page.eval_on_selector("#chatTranscript .who-adv", "e => e.textContent")
    assert who.startswith(KO_NAMES["advisor"])
    assert "오전" in who or "오후" in who
    # a switch mid-conversation rewrites the lines already on screen
    app_page.select_option("#langPickBuddy", "ar")
    app_page.wait_for_timeout(1000)
    who = app_page.eval_on_selector("#chatTranscript .who-adv", "e => e.textContent")
    assert who.startswith("مستشار الخزنة")
    assert "م" in who
