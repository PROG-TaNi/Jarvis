"""Speech-to-text: fallbacks, language handling and phrase tidying. No real API calls, no real models."""
import numpy as np
import pytest

from brain.clients import Clients
from stt.engines import CloudflareWhisper, GroqWhisper, Transcript
from stt.phrases import dictation_command, is_hinglish, is_made_up, is_stop, normalise, split_name, yes_or_no
from stt.transcriber import CannotHear, Transcriber

PCM = np.zeros(16000, np.int16)


class Engine:
    def __init__(self, *results, ready=True):
        self.results, self.ready, self.languages = list(results), ready, []

    async def transcribe(self, pcm, language=None):
        self.languages.append(language)
        r = self.results.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    def unload_if_idle(self): ...


def api_error(status, **headers):
    import httpx2
    from openai import APIStatusError, AuthenticationError, RateLimitError
    cls = {429: RateLimitError, 401: AuthenticationError}.get(status, APIStatusError)
    response = httpx2.Response(status, headers={k.replace("_", "-"): v for k, v in headers.items()},
                               request=httpx2.Request("POST", "https://x.test"))
    return cls("no", response=response, body=None)


def make(cfg, cloud, local=None, online=True):
    async def is_online():
        return online
    return Transcriber(cfg, cloud, local, is_online)


async def test_cloud_first(cfg):
    local = Engine()
    t = make(cfg, Engine(Transcript("hello", "en", "groq")), local)
    assert (await t.transcribe(PCM)).text == "hello" and local.languages == []


async def test_over_the_limit_uses_the_laptop_and_leaves_groq_alone(cfg):
    cloud = Engine(api_error(429, retry_after="60"))
    local = Engine(Transcript("one", "en", "local"), Transcript("two", "en", "local"))
    slow = []
    t = make(cfg, cloud, local)
    assert (await t.transcribe(PCM, slow.append)).text == "one"
    assert (await t.transcribe(PCM, slow.append)).text == "two"
    assert len(cloud.languages) == 1 and slow == ["limit", "limit"]


async def test_the_second_model_takes_over_when_the_first_has_run_out(cfg):
    first, second, local, slow = Engine(api_error(429, retry_after="800")), Engine(*[Transcript(t, "en", "groq") for t in "ab"]), Engine(), []
    t = make(cfg, [first, second], local)
    assert [(await t.transcribe(PCM, slow.append)).text for _ in range(2)] == ["a", "b"]
    assert len(first.languages) == 1 and local.languages == [] and slow == []       # no waiting for the laptop
    assert t.resting(first)[0] > 700 and t.resting(second) is None


async def test_when_groq_itself_is_down_the_second_model_is_not_tried_either(cfg):
    second = Engine()
    t = make(cfg, [Engine(api_error(500)), second], Engine(Transcript("hello", "en", "local")))
    assert (await t.transcribe(PCM)).text == "hello" and second.languages == [] and t.resting(second)


async def test_a_head_start_is_not_worth_the_last_requests_of_the_day(cfg):
    cloud = Engine(Transcript("early", "en", "groq"))
    cloud.left = 60
    assert (await make(cfg, cloud).quick(PCM)).text == "early"
    cloud.left = 10
    with pytest.raises(CannotHear):
        await make(cfg, cloud).quick(PCM)
    assert len(cloud.languages) == 1


async def test_a_retired_model_is_named_and_not_asked_again(cfg, caplog):
    cloud = Engine(api_error(404))
    cloud.model = "whisper-large-v3-turbo"
    t = make(cfg, cloud, Engine(Transcript("one", "en", "local"), Transcript("two", "en", "local")))
    assert [(await t.transcribe(PCM)).text for _ in range(2)] == ["one", "two"] and len(cloud.languages) == 1
    assert "whisper-large-v3-turbo" in caplog.text and "list_models.py" in caplog.text


async def test_offline_still_understands_so_simple_commands_work(cfg):
    import httpx2
    from openai import APIConnectionError
    no_route = APIConnectionError(request=httpx2.Request("POST", "https://x.test"))
    why = []
    t = make(cfg, Engine(no_route), Engine(Transcript("turn on the wifi", "en", "local")), online=False)
    assert (await t.transcribe(PCM, why.append)).text == "turn on the wifi" and why == ["offline"]
    with pytest.raises(CannotHear) as e:
        await make(cfg, Engine(no_route), online=False).transcribe(PCM)
    assert e.value.why == "offline"


@pytest.mark.parametrize("cloud, why", [(Engine(api_error(401)), "bad_key"), (Engine(TimeoutError()), "down"),
                                        (Engine(api_error(429)), "limit"), (Engine(ready=False), "no_key")])
async def test_reasons_without_a_local_engine(cfg, cloud, why):
    with pytest.raises(CannotHear) as e:
        await make(cfg, cloud).transcribe(PCM)
    assert e.value.why == why


async def test_hindi_taken_for_urdu_is_tried_again_as_hindi(cfg):
    cloud = Engine(Transcript("کل موسم کیسا رہے گا", "urdu", "groq"), Transcript("कल मौसम कैसा रहेगा", "hi", "groq"))
    assert (await make(cfg, cloud).transcribe(PCM)).text == "कल मौसम कैसा रहेगा" and cloud.languages == [None, "hi"]
    cloud = Engine(Transcript("Stoppe", "german", "groq"), Transcript("Stop.", "en", "groq"))
    assert (await make(cfg, cloud).transcribe(PCM)).text == "Stop." and cloud.languages == [None, "en"]


async def test_what_is_sent_to_groq(cfg, monkeypatch):
    import httpx2
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    sent = []

    def serve(request):
        sent.append((str(request.url), request.headers["authorization"], request.read()))
        return httpx2.Response(200, json={"text": " Hello there. ", "language": "English", "duration": 1.0, "segments": []},
                               headers={"x-ratelimit-limit-requests": "100", "x-ratelimit-remaining-requests": "93"})
    clients = Clients(cfg, httpx2.MockTransport(serve))
    first, second = GroqWhisper.all(cfg, clients)
    assert await first.transcribe(PCM) == Transcript("Hello there.", "en", "groq")
    assert (first.left, first.allowed) == (93, 100) and (second.model, second.left) == ("whisper-large-v3", None)
    url, auth, body = sent[0]
    assert url == "https://api.groq.com/openai/v1/audio/transcriptions" and auth == "Bearer test-key"
    assert b"whisper-large-v3-turbo" in body and b"RIFF" in body


def named(engine, name):
    engine.name = name
    return engine


async def test_cloudflare_takes_over_before_the_slow_laptop(cfg):
    for problem in (api_error(429, retry_after="800"), api_error(500), api_error(401)):      # used up, down, or a wrong key
        groq, second, local = named(Engine(problem), "groq"), named(Engine(api_error(429)), "groq"), Engine()
        cloudflare, slow = named(Engine(*[Transcript(t, "en", "cloudflare") for t in "ab"]), "cloudflare"), []
        t = make(cfg, [groq, second, cloudflare], local)
        assert [(await t.transcribe(PCM, slow.append)).text for _ in range(2)] == ["a", "b"]
        assert len(groq.languages) == 1 and t.resting(cloudflare) is None and slow == [] == local.languages


async def test_offline_nobody_else_is_asked(cfg):
    cloudflare = named(Engine(), "cloudflare")
    t = make(cfg, [named(Engine(TimeoutError()), "groq"), cloudflare], Engine(Transcript("wifi on", "en", "local")), online=False)
    assert (await t.transcribe(PCM)).text == "wifi on" and cloudflare.languages == []


async def test_what_is_sent_to_cloudflare(cfg, monkeypatch):
    import base64
    import json

    import httpx2
    account, sent, answer = "0123456789abcdef0123456789abcdef", [], {}

    def serve(request):
        sent.append((str(request.url), request.headers["authorization"], json.loads(request.read())))
        return httpx2.Response(200, json={"success": True, "result": answer})
    clients = Clients(cfg, httpx2.MockTransport(serve))
    engine = CloudflareWhisper(cfg, clients)
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "cf-key"), monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "")
    assert not engine.ready
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", account)
    answer.update(text=" Hello there. ", transcription_info={"language": "en"})
    assert engine.ready and await engine.transcribe(PCM) == Transcript("Hello there.", "en", "cloudflare")
    url, auth, body = sent[0]
    assert url == f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/@cf/openai/whisper-large-v3-turbo" and auth == "Bearer cf-key"
    assert base64.b64decode(body["audio"])[:4] == b"RIFF" and "language" not in body
    assert (await engine.transcribe(PCM, "hi")).language == "hi" and sent[1][2]["language"] == "hi"


# --- phrases ------------------------------------------------------------------------------

@pytest.mark.parametrize("text, expected, result", [
    ("Hey Jarvis, what time is it?", False, (True, "what time is it?")),
    ("Jarvis. Open Chrome", False, (True, "Open Chrome")),
    ("हे जार्विस, समय क्या हुआ?", False, (True, "समय क्या हुआ?")),
    ("Hey, Jarvis.", False, (True, "")),
    ("What time is it, Jarvis?", False, (True, "What time is it, Jarvis?")),
    ("What time is it?", False, (False, "What time is it?")),
    ("Hey Travis, play some music", True, (True, "play some music")),
    ("Hey Travis, play some music", False, (False, "Hey Travis, play some music")),
    ("Hey, just a second.", True, (False, "Hey, just a second.")),
    ("The service was great", True, (False, "The service was great")),
])
def test_split_name(text, expected, result):
    assert split_name(text, expected) == result


def test_normalise_keeps_hindi_whole():
    assert normalise("रुको!!  ठीक है।") == "रुको ठीक है" and normalise("That's  ENOUGH.") == "thats enough"


@pytest.mark.parametrize("text", ["Stop.", "stop it!", "Okay, stop.", "Never mind", "That's enough", "Shut up, Jarvis.",
                                  "रुको", "बस करो।", "चुप हो जाओ", "ruk jao yaar", "छोड़ो", "Kuch nahi"])
def test_is_stop(text):
    assert is_stop(text)


@pytest.mark.parametrize("text", ["Stop the music in ten minutes", "Don't stop", "What's a bus stop?", "बस कब आएगी?",
                                  "Nothing beats a good chai", "Shop", "Hello", ""])
def test_is_not_stop(text):
    assert not is_stop(text)


def test_misheard_stop_counts_only_after_interrupting():
    for text in ("SOP.", "Stopp", "Bus.", "Chup", "रूको"):
        assert is_stop(text, interrupting=True), text
    assert not is_stop("SOP.") and not is_stop("Hello", interrupting=True) and not is_stop("And Germany?", interrupting=True)


@pytest.mark.parametrize("text, answer", [
    ("Yes.", True), ("Yeah, go ahead.", True), ("okay", True), ("Haan, kar do.", True), ("हाँ।", True), ("ठीक है, कर दो", True), ("जी हाँ", True), ("kar do na", True),
    ("Do it.", True), ("Sure, shut it down.", True),
    ("No.", False), ("No, don't.", False), ("नहीं", False), ("rehne do", False), ("मत करो", False), ("Yes... no wait", False), ("Stop.", False), ("Cancel", False), ("ना", False),
    ("What time is it?", None), ("okay but save my file first", None), ("", None), ("Hmm.", None),
    ("yes I was telling him the other day that we should go", None),
])
def test_yes_or_no(text, answer):
    assert yes_or_no(text) is answer


@pytest.mark.parametrize("text, hindi", [("volume kam karo", True), ("notepad kholo", True), ("aaj mausam kaisa hai", True), ("What does kya mean?", False),
                                         ("open the band website", False), ("What's the capital of France?", False)])
def test_hindi_in_english_letters(text, hindi):
    assert is_hinglish(text) is hindi


def test_dictation_commands_must_be_all_you_say():
    assert [dictation_command(t) for t in ("Stop dictation.", "New line.", "नई लाइन", "Scratch that.", "Stop")] == ["stop", "line", "line", "take back", "stop"]
    assert dictation_command("Draw a new line under the title.") is None and dictation_command("Please stop by tomorrow") is None


def test_made_up():
    assert is_made_up("", 900, 0.9) and is_made_up(" . ", 900, 0.9)
    assert is_made_up("Thanks for watching!", 900, 0.95)
    assert is_made_up("Thank you.", 230, 0.9) and is_made_up("Thank you.", 900, 0.6)
    assert not is_made_up("Thank you.", 600, 0.9) and not is_made_up("What time is it?", 230, 0.6)
