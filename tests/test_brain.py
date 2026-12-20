"""The router, free-limit bookkeeping and conversation memory, against a fake server (no real API calls)."""
import asyncio
import base64
import json

import pytest

from brain.clients import Clients
from brain.conversation import Conversation
from brain.limits import Usage, limit_rest, retry_after
from brain.persona import situation, spoken_now, system_prompt
from brain.router import Brain, BrainDown, ThinkFilter
from core.config import Config
from tools.base import Call

ASK = [{"role": "user", "content": "hi"}]


def sse(*texts, status=200):
    """A streamed chat answer."""
    events = [{"choices": [{"index": 0, "delta": {"role": "assistant", "content": ""}}]}]
    events += [{"choices": [{"index": 0, "delta": {"content": t}}]} for t in texts]
    events += [{"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}, {"choices": [], "usage": {}}]
    common = {"id": "x", "object": "chat.completion.chunk", "created": 0, "model": "m"}
    body = "".join(f"data: {json.dumps(common | e)}\n\n" for e in events) + "data: [DONE]\n\n"
    import httpx2
    return httpx2.Response(status, headers={"content-type": "text/event-stream"}, content=body.encode())


def error(status, message="nope", **headers):
    import httpx2
    return httpx2.Response(status, headers={k.replace("_", "-"): v for k, v in headers.items()},
                           json={"error": {"message": message}})


class World:
    """Three fake models at two fake providers. `answers` says what each one does."""

    def __init__(self, tmp_path, monkeypatch, keys=("GROQ", "OTHER")):
        import httpx2
        for k in ("GROQ", "OTHER"):
            monkeypatch.setenv(f"T_{k}", f"test-{k}" if k in keys else "")
        self.cfg = Config({"brain": {
            "order": ["groq", "other"], "first_word_timeout_s": 5, "max_output_tokens": 50,   # generous: the laptop may be busy
            "providers": {
                "groq": {"base_url": "https://groq.test/v1", "api_key_env": "T_GROQ",
                         "models": [{"id": "big", "params": {"reasoning_effort": "low"}, "params_hi": {"reasoning_effort": "medium"}},
                                    {"id": "small"}]},
                "other": {"base_url": "https://other.test/v1", "api_key_env": "T_OTHER", "models": [{"id": "backup"}]},
            }}}, tmp_path / "c.yaml")
        self.answers, self.calls, self.requests, self.is_online = {}, [], [], True
        self.now = 1_000_000.0
        self.usage_file = tmp_path / "data" / "usage.json"
        self.clients = Clients(self.cfg, httpx2.MockTransport(self._serve))
        if keys:
            self.clients.get("groq")   # load the openai package now, as Jarvis does at startup
        self.start()

    def start(self):
        async def online():
            return self.is_online
        self.usage = Usage(self.usage_file, lambda: self.now)
        self.brain = Brain(self.cfg, self.clients, self.usage, online)

    async def _serve(self, request):
        body = json.loads(request.content)
        self.calls.append(body["model"])
        self.requests.append((request, body))
        a = self.answers.get(body["model"], sse("ok"))
        if callable(a):
            a = await a() if a.__code__.co_flags & 0x80 else a()
        if isinstance(a, Exception):
            raise a
        return a

    async def ask(self):
        return "".join([p async for p in self.brain.reply(ASK)])


@pytest.fixture
def world(tmp_path, monkeypatch):
    return World(tmp_path, monkeypatch)


async def test_answer_streams_and_is_counted(world):
    world.answers["big"] = sse("Hel", "lo")
    assert [p async for p in world.brain.reply(ASK)] == ["Hel", "lo"]
    request, body = world.requests[0]
    assert body["stream"] and body["reasoning_effort"] == "low" and body["max_completion_tokens"] == 50
    assert request.headers["authorization"] == "Bearer test-GROQ"
    assert world.brain.answered_by.key == "groq/big" and world.usage.used("groq/big") == 1


async def test_hindi_can_have_its_own_settings(world):
    assert [p async for p in world.brain.reply(ASK, "hi")] == ["ok"]
    assert world.requests[0][1]["reasoning_effort"] == "medium"


async def test_limit_moves_on_and_is_remembered_until_it_resets(world):
    world.answers["big"] = error(429, retry_after="120")
    world.answers["small"] = sse("from small")
    assert await world.ask() == "from small"
    assert await world.ask() == "from small"
    assert world.calls == ["big", "small", "small"]   # big was not bothered again
    world.start()                                     # even after a restart
    assert await world.ask() == "from small" and world.calls[-1] == "small"
    world.now += 121
    world.answers["big"] = sse("big is back")
    assert await world.ask() == "big is back"


@pytest.mark.parametrize("failure", [error(500), error(503), error(404), error(400), error(413), sse()])
async def test_other_failures_move_to_the_next_model(world, failure):
    world.answers["big"] = failure
    world.answers["small"] = sse("second")
    assert await world.ask() == "second"


def call(index=0, id=None, name=None, args="", **extra):
    """One piece of a streamed tool call."""
    return {"tool_calls": [{"index": index, **({"id": id, "type": "function"} if id else {}),
                            "function": {**({"name": name} if name else {}), "arguments": args}, **extra}]}


def sse_calls(*deltas, text=None):
    import httpx2
    events = [{"choices": [{"index": 0, "delta": {"role": "assistant", **({"content": text} if text else {})}}]}]
    events += [{"choices": [{"index": 0, "delta": d}]} for d in deltas] + [{"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]}]
    common = {"id": "x", "object": "chat.completion.chunk", "created": 0, "model": "m"}
    body = "".join(f"data: {json.dumps(common | e)}\n\n" for e in events) + "data: [DONE]\n\n"
    return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=body.encode())


TOOL = [{"type": "function", "function": {"name": "volume", "description": "x", "parameters": {"type": "object", "properties": {}}}}]


async def use(world, messages=ASK, **options):
    return [p async for p in world.brain.reply(messages, "en", TOOL, **options)]


async def test_tool_calls_are_put_together_and_come_last(world):
    world.answers["big"] = sse_calls(call(0, "a1", "volume", '{"lev'), call(0, args='el": 40}'), call(1, "a2", "media", '{"action": "pause"}'), text="Okay. ")
    pieces = await use(world)
    assert pieces == ["Okay. ", Call("volume", {"level": 40}, "a1"), Call("media", {"action": "pause"}, "a2")]
    assert world.requests[0][1]["tools"] == TOOL and "tool_choice" not in world.requests[0][1]


async def test_calls_that_share_an_index_and_unreadable_arguments(world):
    world.answers["big"] = sse_calls(call(0, "a1", "volume", "{}"), call(0, "a2", "media", "{oops"))
    assert await use(world) == [Call("volume", {}, "a1"), Call("media", None, "a2")]


async def test_a_garbled_tool_call_is_tried_again_more_calmly(world):
    tries = []

    def garbled_once():
        import httpx2
        tries.append(1)
        bad = httpx2.Response(400, json={"error": {"message": "Failed to call a function", "code": "tool_use_failed", "failed_generation": "{"}})
        return bad if len(tries) == 1 else sse_calls(call(0, "a", "volume", "{}"))
    world.answers["big"] = garbled_once
    assert await use(world) == [Call("volume", {}, "a")]
    assert world.calls == ["big", "big"] and world.requests[1][1]["temperature"] == 0.2
    tries.append(-1)
    world.answers["big"] = lambda: error(400, "Failed to call a function (tool_use_failed)")
    world.answers["small"] = sse("plan b")
    assert await use(world) == ["plan b"] and world.calls[-3:] == ["big", "big", "small"]
    world.answers["big"] = sse("fine")
    assert await use(world) == ["fine"]   # one garbled call is no reason to rest the model


async def test_long_arguments_count_as_progress(world):
    import asyncio
    import httpx2

    class Slow(httpx2.AsyncByteStream):
        async def __aiter__(self):
            for part in ('{"text": "', "a", "b", "c", '"}'):   # each within the limit, all together far over it
                d = call(0, "a", "volume", part) if part[0] == "{" else call(0, args=part)
                yield f'data: {json.dumps({"id": "x", "object": "c", "created": 0, "model": "m", "choices": [{"index": 0, "delta": d}]})}\n\n'.encode()
                await asyncio.sleep(0.25)
            yield b"data: [DONE]\n\n"
    world.answers["big"] = lambda: httpx2.Response(200, headers={"content-type": "text/event-stream"}, stream=Slow())
    assert await use(world) == [Call("volume", {"text": "abc"}, "a")] and world.calls == ["big"]


async def test_nothing_left_to_say_is_fine_after_the_work_is_done(world):
    world.answers["big"] = sse()
    assert await use(world, may_be_empty=True) == [] and world.calls == ["big"]
    await use(world, only_talk=True, max_tokens=99)
    assert world.requests[-1][1]["tool_choice"] == "none" and world.requests[-1][1]["max_completion_tokens"] == 99


def test_only_gemini_gets_its_signatures_back():
    from brain.router import _made_for
    calls = [{"id": "1", "type": "function", "function": {}, "extra_content": {"google": {"thought_signature": "abc"}}}, {"id": "2", "type": "function", "function": {}}]
    history = [{"role": "user", "content": "hi"}, {"role": "assistant", "tool_calls": calls}, {"role": "assistant", "tool_calls": calls[1:]}]
    assert all("extra_content" not in c for m in _made_for("groq", history)[1:] for c in m["tool_calls"])
    signed = _made_for("gemini", history)
    assert signed[1]["tool_calls"] == calls
    assert signed[2]["tool_calls"][0]["extra_content"] == {"google": {"thought_signature": "skip_thought_signature_validator"}}


async def test_slow_first_word_moves_on(world):
    world.cfg.set("brain.first_word_timeout_s", 1)
    world.start()

    async def sleepy():
        await asyncio.sleep(30)
    world.answers["big"] = sleepy
    world.answers["small"] = sse("quick")
    assert await world.ask() == "quick"


async def test_bad_key_skips_the_whole_provider_but_not_after_a_restart(world):
    world.answers["big"] = error(401)
    world.answers["backup"] = sse("other provider")
    assert await world.ask() == "other provider" and world.calls == ["big", "backup"]
    world.start()   # the key may have been fixed
    world.answers["big"] = sse("fixed")
    assert await world.ask() == "fixed"


async def test_provider_unreachable_goes_to_the_next_provider(world):
    import httpx2
    world.answers["big"] = httpx2.ConnectError("refused")
    world.answers["backup"] = sse("other provider")
    assert await world.ask() == "other provider"
    assert world.calls == ["big", "big", "backup"]   # one retry, then the next provider


async def test_dead_connection_is_retried_once(world):
    import httpx2
    tries = []

    def first_fails():
        tries.append(1)
        return httpx2.RemoteProtocolError("server closed the connection") if len(tries) == 1 else sse("fine")
    world.answers["big"] = first_fails
    assert await world.ask() == "fine" and world.calls == ["big", "big"]


async def why(world):
    with pytest.raises(BrainDown) as e:
        await world.ask()
    return e.value


async def test_reasons_when_nothing_works(world, tmp_path, monkeypatch):
    import httpx2
    world.answers = {m: httpx2.ConnectError("no route") for m in ("big", "small", "backup")}
    world.is_online = False
    assert (await why(world)).why == "offline"

    world.is_online = True
    world.answers = {m: error(500) for m in ("big", "small", "backup")}
    assert (await why(world)).why == "down"
    world.answers = {}
    assert await world.ask() == "ok"   # a hiccup everywhere doesn't lock Jarvis out

    world.now += 1000
    world.answers = {"big": error(429, retry_after="300"), "small": error(429, retry_after="60"), "backup": error(500)}
    e = await why(world)
    assert e.why == "limit" and e.wait_s == pytest.approx(60, abs=1)

    assert (await why(World(tmp_path / "b", monkeypatch, keys=()))).why == "no_key"


def give_eyes(world, *models):
    """Mark these models as able to look at pictures, as config.yaml does."""
    for provider in ("groq", "other"):
        for m in world.cfg.get(f"brain.providers.{provider}.models"):
            m["sees"] = m["id"] in models
    world.start()


async def test_a_picture_goes_only_to_models_that_can_see(world):
    give_eyes(world, "small", "backup")
    world.answers["small"] = sse("A red", " mug.")
    assert world.brain.can_see
    assert await world.brain.look(b"jpeg-bytes", "what am I holding?", "Be brief.") == "A red mug."
    assert world.calls == ["small"]                       # "big" comes first, but is blind
    system, user = world.requests[0][1]["messages"]
    assert system == {"role": "system", "content": "Be brief."} and user["role"] == "user"
    text, picture = user["content"]
    assert text == {"type": "text", "text": "what am I holding?"}
    assert picture == {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(b"jpeg-bytes").decode()}}
    assert await world.ask() == "ok" and world.calls[-1] == "big"   # without a picture, nothing changes


async def test_a_picture_moves_on_when_the_first_model_cannot_take_it(world):
    give_eyes(world, "small", "backup")
    world.answers["small"] = error(429, "Rate limit reached. Please try again in 30s.", retry_after="30")
    assert await world.brain.look(b"x", "what is this?", "s") == "ok"
    assert world.calls == ["small", "backup"]
    assert await world.brain.look(b"x", "and now?", "s") == "ok"
    assert world.calls == ["small", "backup", "backup"]   # the limit is remembered


async def test_a_picture_may_take_longer_than_words(world):
    world.cfg.set("brain.first_word_timeout_s", 0.4)
    give_eyes(world, "small")
    world.start()

    async def slow():
        await asyncio.sleep(0.6)                          # more than the 0.4 s a spoken answer gets here
        return sse("A book.")
    world.answers["small"] = slow
    assert await world.brain.look(b"x", "what is this?", "s") == "A book."


async def test_a_picture_nobody_can_look_at(world):
    assert not world.brain.can_see
    with pytest.raises(BrainDown) as e:
        await world.brain.look(b"x", "what is this?", "s")
    assert e.value.why == "no_eyes" and world.calls == []


async def test_failure_mid_answer_does_not_start_over(world):
    import httpx2

    class Dies(httpx2.AsyncByteStream):
        async def __aiter__(self):
            yield b'data: {"id":"x","object":"c","created":0,"model":"m","choices":[{"index":0,"delta":{"content":"Half an"}}]}\n\n'
            raise httpx2.ReadError("gone")

    world.answers["big"] = lambda: httpx2.Response(200, headers={"content-type": "text/event-stream"}, stream=Dies())
    got = []
    with pytest.raises(BrainDown) as e:
        async for p in world.brain.reply(ASK):
            got.append(p)
    assert got == ["Half an"] and e.value.why == "cut" and world.calls == ["big"]


# --- limits --------------------------------------------------------------------------

@pytest.mark.parametrize("message, seconds", [
    ("Rate limit reached ... Please try again in 4m14.5s. Need more?", 254.5),
    ("Please try again in 859.5ms.", 0.8595),
    ("Please try again in 1h2m3s", 3723),
    ("{'@type': 'type.googleapis.com/google.rpc.RetryInfo', 'retryDelay': '34s'}", 34),
    ("Please retry in 12.5s.", 12.5),
    ("Too many requests", None),
])
def test_retry_after_from_the_message(message, seconds):
    assert retry_after(Exception(message)) == (pytest.approx(seconds) if seconds else None)


def test_daily_limits_rest_until_the_provider_resets():
    from brain.limits import limit_rest
    noon_utc = 20_000 * 86400 + 12 * 3600
    daily = Exception("Rate limit exceeded: free-models-per-day")
    assert limit_rest("openrouter", daily, noon_utc) == (12 * 3600, True)
    gemini = Exception("quotaId: GenerateRequestsPerDayPerProjectPerModel-FreeTier, 'retryDelay': '20s'")
    assert limit_rest("gemini", gemini, noon_utc) == (20 * 3600, False)
    assert limit_rest("gemini", Exception("'retryDelay': '20s'"), noon_utc) == (20, False)


def test_usage_resets_each_day_and_survives_a_damaged_file(tmp_path):
    now = [1_700_000_000.0]
    f = tmp_path / "usage.json"
    u = Usage(f, lambda: now[0])
    u.add("a"), u.add("a")
    assert Usage(f, lambda: now[0]).used("a") == 2
    now[0] += 86400
    assert u.used("a") == 0
    f.write_text("{broken")
    assert Usage(f, lambda: now[0]).used("a") == 0


# --- small parts ------------------------------------------------------------------------

@pytest.mark.parametrize("size", [1, 4, 100])
def test_think_filter(size):
    text = "<think>secret < plans</think>Hello <b>you</b> 1 < 2"
    f = ThinkFilter()
    out = "".join(f.feed(text[i:i + size]) for i in range(0, len(text), size)) + f.flush()
    assert out == "Hello <b>you</b> 1 < 2"


def test_conversation_remembers_trims_and_resets():
    now = [0.0]
    c = Conversation(max_turns=2, reset_after_s=600, clock=lambda: now[0])
    for i in range(4):
        c.you_said(f"q{i}")
        c.jarvis_said(f"a{i}")
    c.you_said("now")
    assert [m["content"] for m in c.messages("sys")] == ["sys", "q2", "a2", "q3", "a3", "now"]
    c.jarvis_said("First part.", interrupted=True)
    assert c.messages("s")[-1]["content"] == "First part. —"
    now[0] += 601
    c.you_said("later")
    assert [m["content"] for m in c.messages("sys")] == ["sys", "later"]


def test_conversation_remembers_what_was_done():
    c = Conversation()
    c.you_said("find my resume")
    step = c.used([Call("find_files", {"name": "resume"})])
    step.results[step.calls[0].id] = ("1. resume.pdf, and a lot more", "1. resume.pdf")
    c.jarvis_said("Found one.")
    c.you_said("open it, then read it")
    step = c.used([Call("open_anything", {"name": "1"}, "x1"), Call("read_file", {"file": "1"}, "x2")], "Okay.")
    step.results["x1"] = ("Opened.", "Opened.")
    m = c.messages("s")
    assert [x["role"] for x in m] == ["system", "user", "assistant", "tool", "assistant", "user", "assistant", "tool", "tool"]
    assert m[2]["tool_calls"][0]["function"] == {"name": "find_files", "arguments": '{"name": "resume"}'} and "content" not in m[2]
    assert m[3]["content"] == "1. resume.pdf" and m[3]["tool_call_id"] == m[2]["tool_calls"][0]["id"]   # shortened once the turn is over
    assert m[-1] == {"role": "tool", "tool_call_id": "x2", "content": "It was interrupted."}            # every call needs an answer
    assert c.tools_used_lately() == {"find_files", "open_anything", "read_file"}
    for q in ("a", "b", "c"):
        c.jarvis_said("ok")
        c.you_said(q)
    assert not any("tool_calls" in x for x in c.messages("s")) and not c.tools_used_lately()


def test_conversation_keeps_the_question_if_nothing_was_heard():
    c = Conversation()
    c.you_said("What's the capital of France?")
    c.jarvis_said("", interrupted=True)
    c.you_said("I meant Germany.")
    assert [m["role"] for m in c.messages("s")] == ["system", "user", "user"]


def test_persona(cfg):
    from datetime import datetime
    now = datetime(2026, 12, 13, 16, 5)
    assert spoken_now(now) == "Sunday 13 December 2026, 4:05 PM"
    p = system_prompt(cfg)
    assert "{" not in p and "Jarvis" in p and "2026" not in p and "[silent]" not in p    # always the same, so Groq can reuse it
    s = situation(now, language="hi")
    assert "Sunday 13 December 2026, 4:05 PM" in s and s.endswith("so answer in Hindi.") and "[silent]" not in s
    assert "[silent]" in situation(now, uncertain=True) and "4:05 PM" in situation(now, uncertain=True)


def test_the_time_goes_with_the_latest_message_only():
    c = Conversation()
    c.you_said("Hi"), c.jarvis_said("Hello!"), c.you_said("How long until six?")
    before = c.messages("rules", "It is 4 PM.")
    assert [m["content"] for m in before] == ["rules", "Hi", "Hello!", "[It is 4 PM.]\n\nHow long until six?"]
    c.jarvis_said("Two hours."), c.you_said("Thanks")
    after = c.messages("rules", "It is 5 PM.")
    assert after[:3] == before[:3] and after[3]["content"] == "How long until six?" and after[-1]["content"].startswith("[It is 5 PM.]")


# --- Cloudflare: one more free service, with an account ID next to its key ---------------------------------

@pytest.fixture
def cloudflare(monkeypatch):
    import httpx2
    sent = []
    cfg = Config({"brain": {"order": ["cloudflare"], "providers": {"cloudflare": {
        "base_url": "https://cf.test/accounts/{account}/ai/v1", "api_key_env": "T_CF", "account_env": "T_CF_ID", "models": [{"id": "@cf/glm"}]}}}}, None)

    def serve(request):
        sent.append(str(request.url))
        return error(405)
    monkeypatch.setenv("T_CF", "key"), monkeypatch.setenv("T_CF_ID", "0123456789abcdef0123456789ABCDEF")
    return cfg, Clients(cfg, httpx2.MockTransport(serve)), sent


async def test_cloudflare_needs_both_lines(cloudflare, monkeypatch):
    cfg, clients, _ = cloudflare
    assert clients.has_key("cloudflare") and cfg.secret_env_names() == ["T_CF_ID", "T_CF"]     # both are masked in the logs
    assert str(clients.get("cloudflare").base_url) == "https://cf.test/accounts/0123456789abcdef0123456789ABCDEF/ai/v1/"
    monkeypatch.setenv("T_CF_ID", "")
    assert not clients.has_key("cloudflare") and not cfg.has_key("nobody")


async def test_an_account_id_can_be_a_whole_address(cloudflare, monkeypatch):
    _, clients, _ = cloudflare
    monkeypatch.setenv("T_CF_ID", "https://dash.cloudflare.com/0123456789abcdef0123456789abcdef/ai?x=1")
    assert "/accounts/0123456789abcdef0123456789abcdef/ai/v1" in str(clients.get("cloudflare").base_url)


async def test_warming_up_works_without_a_list_of_models(cloudflare):
    _, clients, sent = cloudflare
    await clients.warm("cloudflare"), await clients.warm("cloudflare")
    assert len(sent) == 1        # refused, but the connection is open


def test_cloudflare_rests_until_its_new_day_or_just_a_moment():
    at = 20_000 * 86400 + 3 * 3600      # 03:00 UTC
    assert limit_rest("cloudflare", Exception("3036: You have used up your daily free allocation of 10,000 neurons."), at) == (21 * 3600, True)
    assert limit_rest("cloudflare", Exception("3040: Capacity temporarily exceeded, please try again."), at) == (20.0, False)


async def test_who_goes_first(world):
    models = world.cfg.get("brain.providers.groq.models")
    models[0]["requests_per_day"], models[1]["last_resort"], models[1]["sees"] = 10, True, True
    world.cfg.get("brain").update(look_up_with={"en": ["groq/big"]}, keep_for_look_ups=3)
    world.start()
    order = lambda **k: [m.id for m in world.brain._candidates(**k)]
    assert order() == ["big", "backup", "small"] and order(with_picture=True) == ["small"]
    for _ in range(7):
        world.usage.add("groq/big")
    assert order() == ["backup", "big", "small"]       # its last three are for looking things up
    world.usage.rest("other", 60, "limit")
    assert order() == ["big", "small"]                 # but they are used if there is nobody else


async def test_the_order_for_talking_can_differ_from_the_order_of_the_services(world):
    world.cfg.get("brain")["talk_first"] = ["groq/big", "other/backup"]
    world.start()
    assert [m.id for m in world.brain._candidates()] == ["big", "backup", "small"]
