"""Writing a mail: opened in Gmail in Comet, from the mail ID you choose, and never sent without your yes. On a pretend laptop."""
from urllib.parse import parse_qs, urlsplit

import pytest

from brain import toolbox
from core.settings import Settings
from tests.test_agent import World, call
from tools import letters
from tools.base import Call
from tools.letters import Draft, written
from tts.text import clean

ROHAN = dict(to="rohan@example.com", subject="Saturday", body="Hi Rohan,\n\nI'll be there at 5 & bring the notes.\n\nBye")


@pytest.fixture
async def world(cfg, ctx, pc, monkeypatch):
    monkeypatch.setattr(letters, "_PATIENCE_S", 0.5), monkeypatch.setattr(letters, "_SENDING_S", 0.4)
    pc.accounts = ["me@gmail.com", "work.me@gmail.com"]
    w = World(cfg, ctx)
    yield w
    w.gate.close()


def opened(pc) -> list[dict]:
    return [{k: v[0] for k, v in parse_qs(urlsplit(d[5:]).query).items()} for d in pc.did if d.startswith("open https://mail.google.com")]


async def test_it_opens_in_comet_asks_for_the_mail_id_and_sends_after_your_yes(world, pc, ctx):
    ctx.mail_ids.used("work.me@gmail.com"), ctx.mail_ids.used("me@gmail.com")
    said = await world.say("mail rohan@example.com that I'll be there on Saturday", [call("write_mail", **ROHAN)])
    assert said == ["From which mail ID should it go: me@gmail.com or work.me@gmail.com?"] and world.asked == [] and world.chat.ended_with_a_question
    await world.gate.in_background(lambda: None)
    assert opened(pc) == [{"authuser": "me@gmail.com", "view": "cm", "fs": "1", "tf": "cm", "to": "rohan@example.com", "su": "Saturday", "body": ROHAN["body"]}]
    assert "press ctrl+enter" not in pc.did
    said = await world.say("from my work one", [call("mail_from", mail_id="work.me@gmail.com")])
    assert world.asked == ['Send the mail, "Saturday", to rohan@example.com from work.me@gmail.com?'] and said == ["Sent."]
    # the first one was closed, so only one new mail was left open
    assert [d.split("?")[0] for d in pc.did] == ["open https://mail.google.com/mail/", "focus Compose Mail - me@gmail.com - Gmail - Comet", "press ctrl+w",
                                                 "open https://mail.google.com/mail/", "focus Compose Mail - work.me@gmail.com - Gmail - Comet", "press ctrl+enter"]
    assert opened(pc)[1]["authuser"] == "work.me@gmail.com" and ctx.mail_ids()[0] == "work.me@gmail.com" and ctx.draft is None


async def test_the_ai_cannot_answer_the_question_for_you(world, pc, ctx):
    ctx.mail_ids.used("work.me@gmail.com"), ctx.mail_ids.used("me@gmail.com")
    question = "From which mail ID should it go: me@gmail.com or work.me@gmail.com?"
    # neither in its next request, which it doesn't get, nor together with the first one
    assert await world.say("mail rohan@example.com that I'm ill, I can't come", [call("write_mail", **ROHAN)], [call("mail_from", mail_id="me@gmail.com")]) == [question]
    assert len(world.brain.requests) == 1
    assert await world.say("mail rohan@example.com that I'm ill", [call("write_mail", **ROHAN), call("mail_from", mail_id="me@gmail.com")]) == [question]
    assert world.asked == [] and "press ctrl+enter" not in pc.did


async def test_the_same_mail_id_is_not_opened_twice_and_no_means_no(world, pc, ctx):
    ctx.mail_ids.used("me@gmail.com")
    world.answer = False
    assert await world.say("mail rohan@example.com that I'll come", [call("write_mail", **ROHAN)]) == ["Should it go from me@gmail.com, or from another mail ID?"]
    said = await world.say("yes that one", [call("mail_from", mail_id="me@gmail.com")])
    assert said == ["Okay, not sent. It's in Gmail; say send it when it's right."] and len(opened(pc)) == 1 and "press ctrl+enter" not in pc.did
    world.answer = True
    assert await world.say("ok send it now", [call("send_mail")]) == ["Sent."] and len(world.asked) == 2 and pc.did[-1] == "press ctrl+enter"


async def test_the_first_time_it_learns_your_mail_id_from_gmail(world, pc, ctx):
    heard = []
    ctx.meanwhile = lambda words: heard.append(words[0])
    assert ctx.mail_ids() == []
    said = await world.say("write a mail to rohan@example.com about Saturday", [call("write_mail", **ROHAN)])
    assert said == ["Should it go from me@gmail.com, or from another mail ID?"] and heard == ["I'm opening Gmail."] and "authuser" not in opened(pc)[0]


async def test_a_mail_id_you_named_yourself_needs_no_question(world, pc, ctx):
    ctx.mail_ids.used("me@gmail.com"), ctx.mail_ids.used("work.me@gmail.com")
    said = await world.say("mail rohan@example.com from work.me@gmail.com that I'll come", [call("write_mail", **ROHAN, sender="work.me@gmail.com")], [])
    assert said == ["Sent."] and len(world.asked) == 1 and len(opened(pc)) == 1
    # the AI can't choose it for you
    assert "From which mail ID" in (await world.say("mail rohan@example.com that I'll come", [call("write_mail", **ROHAN, sender="work.me@gmail.com")]))[0]


async def test_addresses_are_never_made_up(world, pc, ctx):
    ctx.mail_ids.used("me@gmail.com")
    said = await world.say("mail Rohan that I'll be late", [call("write_mail", **ROHAN | {"to": "rohan@gmail.com"})])
    assert said == ["I don't have an address for Rohan, so tell me that too. Should it go from me@gmail.com, or from another mail ID?"]
    assert "to" not in opened(pc)[0]
    said = await world.say("from that one, and his address is rohan dot m at example dot com", [call("mail_from", mail_id="me@gmail.com", to="rohan.m@example.com")], [])
    assert opened(pc)[-1]["to"] == "rohan.m@example.com" and world.asked == ['Send the mail, "Saturday", to rohan.m@example.com from me@gmail.com?'] and said == ["Sent."]
    ctx.mailbox.senders.add("boss@corp.example")   # an address from a mail you asked about is fine too
    await world.say("reply to my boss that I'm fine", [call("write_mail", to="boss@corp.example", subject="Re: You", body="All good.")])
    assert opened(pc)[-1]["to"] == "boss@corp.example"


async def test_it_is_sent_once_and_without_gaps(world, pc, ctx):
    ctx.mail_ids.used("me@gmail.com")
    await world.say("mail rohan@example.com that I'll come", [call("write_mail", **ROHAN | {"body": "Hi Rohan,\n\nI'll come.\n\nBest regards,\n[Your Name]"})])
    assert opened(pc)[0]["body"] == "Hi Rohan,\n\nI'll come."
    await world.gate.in_background(lambda: None)
    pc.open.insert(1, pc.open[0].__class__(999, "Compose Mail - me@gmail.com - Gmail - Comet", pc.open[0].exe))   # another mail you were writing
    assert await world.say("from that one, and tell me when it's done", [call("mail_from", mail_id="me@gmail.com")], [call("send_mail")], ["Done."]) == ["Sent.", "Done."]
    assert len(world.asked) == 1 and pc.did.count("press ctrl+enter") == 1
    said = await world.say("mail hr@example.com for leave", [call("write_mail", to="hr@example.com", subject="Leave", body="I need leave on [date].")], ["Which day?"])
    assert said == ["Which day?"] and len(opened(pc)) == 1


def test_an_ending_without_a_name():
    from tools.mail import _signed
    assert _signed("Hi,\n\nIt drips.\n\nBest regards,", "") == "Hi,\n\nIt drips." and _signed("It drips.\n\nBest regards,", "Asha") == "It drips.\n\nBest regards,\nAsha"
    assert _signed("Hi,\n\nIt drips.\n\nThanks", "") == "Hi,\n\nIt drips.\n\nThanks" and _signed("Best,\n[Your Name]\nPS: call me", "") == "Best,\n[Your Name]\nPS: call me"


async def test_your_name_goes_under_it(world, pc, ctx, monkeypatch):
    monkeypatch.setitem(ctx.cfg.data["assistant"], "user_name", "Asha")
    ctx.mail_ids.used("me@gmail.com")
    await world.say("mail rohan@example.com that I'll come", [call("write_mail", **ROHAN | {"body": "I'll come.\n\nBest,\n[Your Name]"})])
    assert opened(pc)[0]["body"] == "I'll come.\n\nBest,\nAsha"


async def test_without_a_recipient_nothing_is_sent(world, pc, ctx):
    ctx.mail_ids.used("me@gmail.com")
    await world.say("write a mail to my landlord about the tap", [call("write_mail", to="landlord", subject="Tap", body="It drips.")])
    assert await world.say("the first one", [call("mail_from", mail_id="me@gmail.com")]) == ["It's open in Gmail. Fill in who it goes to, then say send it."]
    assert world.asked == [] and "press ctrl+enter" not in pc.did


async def test_when_something_is_wrong(world, pc, ctx):
    ctx.mail_ids.used("me@gmail.com")
    run = lambda name, **a: world.gate.run(Call(name, a))
    assert "can't see a new mail" in (await run("send_mail")).say[0] and "no mail waiting" in (await run("mail_from", mail_id="me@gmail.com")).say[0]
    ctx.new_turn("mail rohan@example.com from new.me@gmail.com")
    await run("write_mail", **ROHAN)
    ctx.new_turn("from new.me@gmail.com")
    assert "isn't signed in" in (await run("mail_from", mail_id="new.me@gmail.com")).say[0] and world.asked == []
    assert "don't know that mail ID" in (await run("mail_from", mail_id="stranger@evil.example")).say[0]
    assert (await run("write_mail", to="a@example.com", subject="Card", body="It's 4111 1111 1111 1111")).say[0] == "I never put passwords, keys or card numbers into a mail."
    pc.gmail_sends = False   # Gmail shows an error, so the mail stays on the screen
    await run("write_mail", **ROHAN)
    ctx.new_turn("from me@gmail.com")
    assert "hasn't confirmed it" in (await run("mail_from", mail_id="me@gmail.com")).say[0]
    pc.window("Notepad", "Compose Mail - me@gmail.com - Gmail - notes.txt")   # only a browser counts
    pc.open = pc.open[:1]
    assert "can't see a new mail" in (await run("send_mail")).say[0]


async def test_you_can_go_back_to_another_window_while_gmail_opens(world, pc, ctx):
    ctx.mail_ids.used("me@gmail.com")
    await world.say("mail rohan@example.com that I'll come", [call("write_mail", **ROHAN)])
    await world.gate.in_background(lambda: None)
    pc.window("Jarvis", "Jarvis")
    assert await world.say("from that one", [call("mail_from", mail_id="me@gmail.com")]) == ["Sent."]
    assert len(opened(pc)) == 1 and pc.did[-2:] == ["focus Compose Mail - me@gmail.com - Gmail - Comet", "press ctrl+enter"]


async def test_a_long_text_goes_on_the_clipboard(world, pc, ctx):
    ctx.mail_ids.used("me@gmail.com")
    text = "नमस्ते रोहन, " * 120
    await world.say("mail rohan@example.com a long one", [call("write_mail", **ROHAN | {"body": text})])
    assert "body" not in opened(pc)[0] and pc.clipboard == text.strip()
    assert "Press Control V" in " ".join(await world.say("from that", [call("mail_from", mail_id="me@gmail.com")])) and world.asked == []


async def test_another_browser_if_comet_is_missing(world, pc, ctx):
    pc.has_comet = False
    ctx.mail_ids.used("me@gmail.com")
    await world.say("mail rohan@example.com that I'll come", [call("write_mail", **ROHAN)])
    assert len(opened(pc)) == 1


def test_which_mail_id_you_mean(ctx):
    for a in ("hello.everyone7@gmail.com", "work.me@gmail.com"):
        ctx.mail_ids.used(a)
    assert [ctx.mail_ids.meant(w) for w in ("the work me one", "work", "HELLO.everyone7@gmail.com", "hello everyone 7", "nobody", "me")] == [
        "work.me@gmail.com", "work.me@gmail.com", "hello.everyone7@gmail.com", "hello.everyone7@gmail.com", None, None]
    assert ctx.mail_ids.meant("new.work.me@gmail.com") is None   # a similar address is the wrong one
    assert written("Rohan dot Mehta at Gmail dot com") == "rohan.mehta@gmail.com" and written("meet me at five") == "meet me at five"


def test_small_things(cfg, tmp_path):
    assert clean("From me@gmail.com or a.b@corp.co.in?") == "From me at gmail dot com or a dot b at corp dot co dot in?" or clean("From me@gmail.com?") == "From me at gmail dot com?"
    assert letters.link(Draft(["a@b.com"], [], "Hi & bye", "x\ny")).endswith("to=a%40b.com&su=Hi%20%26%20bye&body=x%0Ay")
    before = cfg.get("mail.ids")
    try:
        settings = Settings(cfg, tmp_path / "s.json")
        assert settings.change("mail.ids", "me@gmail.com; nonsense  work.me@gmail.com, me@gmail.com") == "me@gmail.com, work.me@gmail.com"
        assert settings.public()["mail_ids"] == "me@gmail.com, work.me@gmail.com"
    finally:
        cfg.set("mail.ids", before)
    assert all("mail" in toolbox.groups_for(t) for t in ("mail Rohan that I'm late", "send it", "bhej do", "रोहन को मेल भेजो"))
