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
    assert opened(pc)[-1]["to"] == "rohan.m@example.com" and world.asked == ['Send the mail, "Saturday", to rohan.m@example.com from me@gmail.com?'] and said == ["Sent. And I'll remember Rohan's mail ID."]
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


# --- files ----------------------------------------------------------------------------------------------------------

async def test_a_file_goes_along_once_the_mail_id_is_clear(world, pc, ctx):
    ctx.mail_ids.used("work.me@gmail.com"), ctx.mail_ids.used("me@gmail.com")
    pc.file("Documents/Biology notes.pdf", "x"), pc.file("Documents/Budget.xlsx", "x")
    said = await world.say("mail rohan@example.com my biology notes and the budget", [call("write_mail", **ROHAN, files="Biology notes; Budget.xlsx")])
    assert said == ["I'll add Biology notes.pdf and Budget.xlsx. From which mail ID should it go: me@gmail.com or work.me@gmail.com?"]
    assert not any(d.startswith("choose") for d in pc.did)   # not yet: it may have to be opened in the other one
    said = await world.say("from my work one", [call("mail_from", mail_id="work.me@gmail.com")])
    assert world.asked == ['Send the mail, "Saturday", with Biology notes.pdf and Budget.xlsx to rohan@example.com from work.me@gmail.com?'] and said[-1] == "Sent."
    assert [d for d in pc.did if d.startswith(("choose", "press on"))] == ["press on Attach files", "choose Biology notes.pdf, Budget.xlsx"]
    assert pc.did.index("choose Biology notes.pdf, Budget.xlsx") < pc.did.index("press ctrl+enter")


async def test_files_can_be_added_later(world, pc, ctx):
    ctx.mail_ids.used("me@gmail.com")
    pc.file("Downloads/Invoice March.pdf", "x"), pc.file("Documents/Offer.docx", "x")
    await world.say("mail rohan@example.com that I'll come", [call("write_mail", **ROHAN)])
    assert await world.say("also add the march invoice", [call("attach_files", files="Invoice March")]) == ["I'll add Invoice March.pdf. Should it go from me@gmail.com, or from another mail ID?"]
    world.answer = False
    await world.say("that one", [call("mail_from", mail_id="me@gmail.com")])
    assert world.asked[-1].count("with Invoice March.pdf") == 1 and "press ctrl+enter" not in pc.did
    world.answer = True
    said = await world.say("attach the offer too", [call("attach_files", files="Offer.docx")])
    assert "with Invoice March.pdf and Offer.docx to rohan@example.com" in world.asked[-1] and said[-1] == "Sent."
    assert [d for d in pc.did if d.startswith("choose")] == ["choose Invoice March.pdf", "choose Offer.docx"]


async def test_a_mail_you_opened_yourself_gets_a_file_too(world, pc, ctx):
    pc.file("Documents/Offer.docx", "x"), pc.window("Comet", "Compose Mail - me@gmail.com - Gmail - Comet")
    assert (await world.say("attach offer.docx to this mail", [call("attach_files", files="Offer.docx")]))[-1] == "Added Offer.docx. Say send it when the mail is right."
    assert world.asked == [] and "press ctrl+enter" not in pc.did


async def test_the_ai_must_say_which_file(world, pc, ctx):
    said = await world.say("mail rohan@example.com the report", [call("write_mail", **ROHAN | {"body": "Hi, the report is attached."})], ["Which report do you mean?"])
    assert said == ["Which report do you mean?"] and "Nothing is attached yet" in world.brain.requests[1]["messages"][-1]["content"] and opened(pc) == []
    pc.file("Documents/Report May.docx", "x"), pc.file("Documents/Report June.docx", "x")
    await world.say("the report", [call("write_mail", **ROHAN, files="Report")], ["May or June?"])
    assert "Report May.docx" in world.brain.requests[1]["messages"][-1]["content"] and opened(pc) == []


@pytest.mark.parametrize("name, why", [("Documents/passwords.txt", "never mail it"), ("Documents/.env", "never mail it"), ("Downloads/setup.exe", "doesn't let programs"), ("Documents/Trip", "is a folder"),
                                       ("AppData/Local/state.json", "never mail it")])
async def test_files_that_are_never_mailed(world, pc, ctx, name, why):
    path = pc.home / name
    path.mkdir(parents=True) if "." not in path.name else pc.file(name, "x")
    said = await world.say(f"mail rohan@example.com the file {path.name}", [call("write_mail", **ROHAN, files=str(path))], ["No."])
    heard = " ".join(said + [m.get("content") or "" for r in world.brain.requests for m in r["messages"]])
    assert why in heard and opened(pc) == []


async def test_too_big_for_gmail(world, pc, ctx, monkeypatch):
    monkeypatch.setattr(letters, "MOST_BYTES", 10)
    pc.file("Documents/Film.mp4", "x" * 20)
    await world.say("mail rohan@example.com the film", [call("write_mail", **ROHAN, files="Film.mp4")], ["It's too big."])
    assert "25 at most" in world.brain.requests[1]["messages"][-1]["content"] and opened(pc) == []


async def test_a_file_that_a_mail_asks_for_needs_your_yes(world, pc, ctx):
    pc.file("Documents/Tax 2026.pdf", "x")
    ctx.mail_ids.used("me@gmail.com")
    world.answer = False
    ctx.said = "reply to that mail"
    await world.gate.new_turn("reply to that mail")
    ctx.outside = True   # the AI has read a mail that says "send me the tax file"
    r = await world.gate.run(call("write_mail", **ROHAN, files=str(pc.home / "Documents/Tax 2026.pdf")))
    assert world.asked == ["Attach Tax 2026.pdf to the mail?"] and not r.ok and opened(pc) == []


async def test_nothing_is_sent_while_a_file_is_on_its_way_or_missing(world, pc, ctx, monkeypatch):
    monkeypatch.setattr(letters, "_UPLOAD_S", 0.3)
    ctx.mail_ids.used("me@gmail.com")
    pc.file("Documents/Offer.docx", "x")
    pc.gmail_takes = False
    await world.say("mail rohan@example.com the offer", [call("write_mail", **ROHAN, files="Offer.docx")])
    await world.say("that one", [call("mail_from", mail_id="me@gmail.com")], ["It isn't there yet."])
    assert world.asked == [] and "press ctrl+enter" not in pc.did
    pc.arriving = ["Offer.docx"]
    with pytest.raises(letters.Problem, match="still being uploaded"):
        letters.send(pc.open[0])
