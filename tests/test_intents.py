"""Simple commands in English, Hinglish and Hindi: what Jarvis understands by itself, and what it leaves to the AI."""
from types import SimpleNamespace

import pytest

from brain import intents, toolbox   # noqa: F401  (toolbox registers the tools)
from tools.base import TOOLS, nfc, tidy_arguments

UNDERSTOOD = {
    "volume": [
        ("Volume up.", {"change": 10}), ("turn up the volume", {"change": 10}), ("volume badhao", {"change": 10}), ("आवाज़ बढ़ाओ", {"change": 10}),
        ("वॉल्यूम कम कर दो", {"change": -10}), ("louder please", {"change": 10}), ("turn it down a bit", {"change": -10}),
        ("volume up 20", {"change": 20}), ("volume up to 20", {"level": 20}), ("turn the volume up to 60", {"level": 60}),
        ("increase the volume by 20", {"change": 20}), ("Set the volume to 50%.", {"level": 50}), ("volume 30 kar do", {"level": 30}),
        ("वॉल्यूम को पचास कर दो", {"level": 50}), ("raise the volume to 80 percent", {"level": 80}), ("full volume", {"level": 100}),
        ("mute", {"mute": True}), ("Unmute.", {"mute": False}), ("म्यूट कर दो", {"mute": True}), ("आवाज़ बंद करो", {"mute": True}), ("what's the volume?", {})],
    "brightness": [
        ("brightness up", {"change": 20}), ("brightness 70", {"level": 70}), ("स्क्रीन की रोशनी कम करो", {"change": -20}), ("make it brighter", {"change": 20}),
        ("dim the screen", {"change": -20})],
    "media": [
        ("pause", {"action": "pause"}), ("गाना रोको", {"action": "pause"}), ("gaana band karo", {"action": "pause"}), ("next song", {"action": "next"}),
        ("अगला गाना चलाओ", {"action": "next"}), ("previous track", {"action": "previous"}), ("what song is this?", {"action": "what_is_playing"}), ("play", {"action": "play"}),
        ("play music", {"action": "play"}), ("गाना चलाओ", {"action": "play"})],
    "play_music": [
        ("Do you play some songs on Spotify?", {}), ("play some music", {}), ("play something on spotify", {}), ("koi accha gaana chalao", {}), ("स्पॉटिफ़ाई पर गाना चलाओ", {}),
        ("Play Shape of You by Ed Sheeran on Spotify", {"what": "Shape of You", "by": "Ed Sheeran"}), ("can you play Believer by Imagine Dragons?", {"what": "Believer", "by": "Imagine Dragons"}),
        ("play Kesariya on Spotify", {"what": "Kesariya"}), ("play the song Tum Hi Ho", {"what": "Tum Hi Ho"}), ("spotify par Kesariya chalao", {"what": "Kesariya"}),
        ("play songs by Arijit Singh", {"what": "Arijit Singh", "kind": "artist"}), ("play some songs by Arijit Singh on Spotify", {"what": "Arijit Singh", "kind": "artist"}),
        ("play Punjabi songs", {"what": "Punjabi songs", "kind": "playlist"}), ("Arijit Singh ke gaane chalao", {"what": "Arijit Singh songs", "kind": "playlist"}),
        ("play the album Divide by Ed Sheeran", {"what": "Divide", "by": "Ed Sheeran", "kind": "album"}), ("play my playlist Gym on Spotify", {"what": "Gym", "kind": "playlist"})],
    "wifi": [("turn off the wifi", {"on": False}), ("Turn on Wi-Fi.", {"on": True}), ("वाई-फ़ाई बंद करो", {"on": False}), ("wifi on", {"on": True})],
    "computer_status": [("how much battery is left?", {"about": "battery"}), ("बैटरी कितनी है", {"about": "battery"}), ("am I online?", {"about": "network"}),
                        ("how much RAM is being used?", {"about": "performance"})],
    "screenshot": [("take a screenshot", {}), ("स्क्रीनशॉट लो", {}), ("screenshot of this window", {"area": "window"})],
    "power": [
        ("lock the screen", {"action": "lock"}), ("लैपटॉप लॉक कर दो", {"action": "lock"}), ("put the laptop to sleep", {"action": "sleep"}),
        ("Shut down the laptop.", {"action": "shut_down"}), ("लैपटॉप बंद करो", {"action": "shut_down"}), ("restart my computer", {"action": "restart"}),
        ("cancel the shutdown", {"action": "cancel"})],
    "clock": [("What time is it?", {"about": "time"}), ("time kya hua hai", {"about": "time"}), ("कितने बजे हैं", {"about": "time"}),
              ("what's the date today", {"about": "date"}), ("आज कौन सा दिन है", {"about": "date"})],
    "timer": [
        ("set a timer for 10 minutes", {"action": "set", "seconds": 600}), ("10 minute timer", {"action": "set", "seconds": 600}),
        ("दस मिनट का टाइमर लगाओ", {"action": "set", "seconds": 600}), ("आधे घंटे का टाइमर लगा दो", {"action": "set", "seconds": 1800}),
        ("set a timer for 1.5 hours", {"action": "set", "seconds": 5400}),
        ("set a timer for 1 hour 30 minutes for the cake", {"action": "set", "seconds": 5400, "label": "the cake"}),
        ("remind me in 20 minutes to call mum", {"action": "set", "seconds": 1200, "label": "call mum"}), ("cancel the timer", {"action": "cancel"})],
    "open_anything": [
        ("open notepad", {"name": "notepad"}), ("Can you open Chrome please?", {"name": "Chrome"}), ("नोटपैड खोलो", {"name": "नोटपैड"}),
        ("open downloads", {"name": "downloads"}), ("Open youtube.com.", {"name": "youtube.com"}), ("open gmail", {"name": "gmail"}),
        ("word kholo", {"name": "word"}), ("go to youtube", {"name": "youtube"}), ("open the browser", {"name": "the browser"})],
    "window": [
        ("close notepad", {"action": "close", "name": "Notepad"}), ("नोटपैड बंद कर दो", {"action": "close", "name": "Notepad"}), ("close this window", {"action": "close"}),
        ("minimise this", {"action": "minimise"}), ("maximize chrome", {"action": "maximise", "name": "Google Chrome"}), ("show the desktop", {"action": "show_desktop"}),
        ("snap this to the left", {"action": "left_half"})],
    "search_web": [
        ("search for wireless earbuds on Amazon", {"query": "wireless earbuds", "site": "amazon"}), ("search Amazon for C++ books", {"query": "C++ books", "site": "amazon"}),
        ("google best biryani in Pune", {"query": "best biryani in Pune"}), ("यूट्यूब पर अरिजीत सिंह के गाने चलाओ", {"query": "अरिजीत सिंह के गाने", "site": "youtube"}),
        ("search for life on Mars", {"query": "life on Mars"}), ("play Despacito on YouTube", {"query": "Despacito", "site": "youtube"})],
    "take_note": [("take a note that the gas cylinder is coming on Friday", {"text": "The gas cylinder is coming on Friday"}),
                  ("note down buy milk, eggs and bread", {"text": "Buy milk, eggs and bread"}), ("नोट करो कल मीटिंग है", {"text": "कल मीटिंग है"})],
    "dictation": [("start dictation", {"on": True}), ("डिक्टेशन शुरू करो", {"on": True}), ("type what I say", {"on": True})],
    "weather": [("what's the weather?", {}), ("आज मौसम कैसा है", {}), ("will it rain tomorrow", {"day": "tomorrow"}), ("कल का मौसम कैसा रहेगा", {"day": "tomorrow"})],
    "press_keys": [("copy that", {"keys": "ctrl+c"}), ("paste", {"keys": "ctrl+v"}), ("save the file", {"keys": "ctrl+s"}), ("close the tab", {"keys": "ctrl+w"}),
                   ("press enter", {"keys": "enter"}), ("press control s", {"keys": "control+s"}), ("go back", {"keys": "alt+left"})],
    "look": [(t, {"question": q}) for t, q in (
        ("What am I holding?", "what am i holding"), ("what's in my hand", "whats in my hand"), ("Can you see what I'm wearing?", "can you see what im wearing"), ("look at this", "look at this"),
        ("How do I look?", "how do i look"), ("what do you see?", "what do you see"), ("do I look okay in this shirt", "do i look okay in this shirt"), ("मेरे हाथ में क्या है?", "मेरे हाथ में क्या है"),
        ("bata mere haath mein kya hai", "bata mere haath mein kya hai"), ("मैंने क्या पकड़ा है", "मैंने क्या पकड़ा है"), ("मैंने क्या पकड़ा हुआ है", "मैंने क्या पकड़ा हुआ है"), ("main kaisi lag rahi hoon", "main kaisi lag rahi hoon"),
        ("मैं कैसा लग रहा हूँ?", "मैं कैसा लग रहा हूँ"), ("तुम्हें क्या दिख रहा है?", "तुम्हें क्या दिख रहा है"), ("maine kya pehna hai", "maine kya pehna hai"), ("ये देखो", "ये देखो"))],
    "who_is_there": [(t, {}) for t in ("Can you see me?", "Who am I?", "do you recognise me", "who's there?", "मुझे पहचानते हो?", "main kaun hoon", "मैं कौन हूँ", "क्या तुम मुझे देख सकते हो", "सामने कौन है")],
    "take_photo": [(t, {}) for t in ("take a photo", "Take a selfie.", "click my picture", "take a picture of me", "मेरी फ़ोटो लो", "ek selfie lo", "फोटो खींचो")],
    "learn_face": [("learn my face", {}), ("learn my face again", {"again": True}), ("मेरा चेहरा याद कर लो", {}), ("mera chehra yaad karo", {}), ("forget my face", {"forget": True}),
                   ("मेरा चेहरा भूल जाओ", {"forget": True})],
    "camera_feature": [(t, {"feature": f, "on": on}) for t, f, on in (
        ("turn on hand control", "hands", True), ("hand control off", "hands", False), ("Start gesture control.", "hands", True), ("stop hand control", "hands", False), ("gesture mode on", "hands", True),
        ("हैंड कंट्रोल चालू करो", "hands", True), ("हैंड कंट्रोल बंद कर दो", "hands", False), ("hand control", "hands", True), ("control the mouse with my hand", "hands", True),
        ("lock the laptop when I leave", "lock", True), ("when I walk away, lock the screen", "lock", True), ("don't lock the laptop when I leave", "lock", False), ("जब मैं जाऊँ तो लैपटॉप लॉक कर देना", "lock", True),
        ("mere jaane par laptop lock kar dena", "lock", True), ("greet me when I sit down", "greet", True), ("say hello when I come back", "greet", True), ("stop greeting me", "greet", False),
        ("जब मैं आऊँ तो नमस्ते बोलना", "greet", True), ("pause the video when I look away", "pause", True), ("pause when I'm not looking", "pause", True), ("don't pause the video when I look away", "pause", False),
        ("जब मैं न देखूँ तो वीडियो रोक देना", "pause", True), ("turn on the camera", "all", True), ("कैमरा चालू करो", "all", True))],
    "mouse": [("scroll down", {"action": "scroll_down"}), ("नीचे स्क्रॉल करो", {"action": "scroll_down"}), ("click here", {"action": "click"})],
}

LEFT_TO_THE_AI = """what's the capital of France? | type hello world | what time is it in London? | tell me a joke | open word and excel | how are you
    | set an alarm for 7 am | open notepad and write a poem | open the door | open my resume | close everything | search my files for resume | press the any key
    | set the volume to 500 | note | what's the weather in Pune this weekend | turn it up to eleven thousand | how do I shut down a server?
    | look up the capital of France in my notes | look at this website | what is this? | what am I holding against you | how do I look up a word | who am I talking to | lock the door when I leave
    | take a photo of the screen and send it to mum | hand me the file | remember my birthday | turn off the camera | who is there in the cabinet | see you when I come back
    | why is the volume so low | remind me to call mum tomorrow | lock the door | delete notepad | is it dark outside? | next week I'm free""".split("|")


@pytest.mark.parametrize("tool, text, args", [(tool, text, args) for tool, rows in UNDERSTOOD.items() for text, args in rows])
def test_understood(ctx, tool, text, args):
    ctx.timers._running["pretend"] = None   # "check the timer" only means something while one is running
    calls = intents.match(text, ctx)
    assert [(c.name, c.args) for c in calls] == [(tool, {k: nfc(v) if isinstance(v, str) else v for k, v in args.items()})]


@pytest.mark.parametrize("text", [t.strip() for t in LEFT_TO_THE_AI])
def test_left_to_the_ai(ctx, text):
    assert intents.match(text, ctx) == []


@pytest.mark.parametrize("text, seconds", [
    ("1 hour 30 minutes", 5400), ("half an hour", 1800), ("an hour and a half", 5400), ("one and a half hours", 5400), ("twenty five minutes", 1500),
    ("साढ़े तीन घंटे", 12600), ("डेढ़ घंटे", 5400), ("१० मिनट", 600), ("90 seconds", 90), ("ek ghanta", 3600), ("two and a half minutes", 150),
    ("pasta", None), ("10", None), ("10 minutes of peace", None)])
def test_lengths_of_time(text, seconds):
    assert intents.duration(nfc(text)) == seconds


@pytest.mark.parametrize("text", ["switch off all the camera features", "turn all camera features off", "disable the camera features", "close all of the camera stuff",
                                  "camera ke saare features band karo", "कैमरे का सब कुछ बंद करो", "कैमरे के सारे फ़ीचर्स बंद कर दो"])
def test_all_camera_features_off(ctx, text):
    assert [(c.name, c.args) for c in intents.match(text, ctx)] == [("camera_feature", {"feature": "all", "on": False})]


@pytest.mark.parametrize("text", ["turn off the camera", "कैमरा बंद करो", "close the camera", "stop watching me"])
def test_camera_off_means_jarvis_only_while_it_uses_the_camera(ctx, text):
    """Otherwise it may be about the Windows camera app."""
    status = {"on": False, "greet": False, "lock": True, "pause": False, "hands": False}
    ctx.eyes = SimpleNamespace(status=status, is_on=status.get)
    assert [(c.name, c.args) for c in intents.match(text, ctx)] == [("camera_feature", {"feature": "all", "on": False})]
    status["lock"] = False
    assert "camera_feature" not in [c.name for c in intents.match(text, ctx)]


def test_time_left_needs_a_running_timer(ctx):
    assert intents.match("how much time is left?", ctx) == []   # on what? The AI can ask


def test_every_instant_command_uses_a_real_tool_correctly(ctx):
    """The commands skip the AI, so nothing else would notice a typo in a tool's name or arguments."""
    for tool, rows in UNDERSTOOD.items():
        for _, args in rows:
            assert set(tidy_arguments(TOOLS[tool], args)) == set(args), (tool, args)


@pytest.mark.parametrize("text", ["play another song", "play this song", "play the video by Rohan", "play the recording by my teacher", "अरिजीत सिंह का गाना चलाओ", "play the next episode",
                                  "play a game by yourself on youtube"])
def test_music_that_is_left_to_the_ai(ctx, text):
    assert not any(c.name == "play_music" for c in intents.match(text, ctx))


NEW, TODAY = {"search": "is:unread newer_than:2d", "count": 6}, {"search": "newer_than:1d", "count": 6}


@pytest.mark.parametrize("text, args", [
    ("Tell me if I get some new emails or not.", NEW), ("Do I have any new mails?", NEW), ("any unread mail?", NEW), ("Have I got any new email today?", NEW), ("did I get any mails today", TODAY),
    ("check my email", {}), ("read me my latest emails", {}), ("Can you read my mails please?", {}), ("what's in my inbox", {}), ("Tell me the last mail I got", {"count": 1}), ("what's my latest email?", {"count": 1}),
    ("koi naya mail aaya hai kya", NEW), ("क्या कोई नया मेल आया है?", NEW), ("मेरे मेल पढ़ो", {}), ("mera mail check karo", {})])
def test_questions_about_new_mail_are_looked_at_first(ctx, text, args):
    assert intents.match(text, ctx) == []   # the answer still comes from the AI
    [call] = intents.first_look(text, ctx)
    assert (call.name, call.args) == ("check_mail", args)


@pytest.mark.parametrize("text", ["open my mail", "mail Rohan that I'm late", "send an email", "did I get a mail from Amazon?", "tell me when I get a new mail", "read the file", "write a mail to my boss",
                                  "what is an email", "delete my mails"])
def test_other_mail_requests_are_not(ctx, text):
    assert intents.first_look(text, ctx) == []
