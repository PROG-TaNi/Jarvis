"""Names instead of mail IDs: the list of people, and mails that go out from your usual mail ID without asking which one. On a pretend laptop."""
import json

import pytest

from core.settings import Settings
from tests.test_agent import call
from tests.test_letters import opened, world  # noqa: F401  (a fixture)
from tools.people import People, as_person

MAIL = dict(subject="Saturday", body="Hi Rohan,\n\nI'll be there at 5.\n\nBye")


def test_the_list_keeps_what_you_typed(tmp_path):
    p = People(tmp_path / "people.json")
    told = []
    p.listeners.append(lambda: told.append(1))
    asha = p.save("  Asha   Rao ", "<asha.rao@example.com>")
    p.save("Rohan Mehta", "rohan@example.com"), p.save("asha rao", "asha@example.com")   # the same person, with a new mail ID
    assert [(i["name"], i["mail"]) for i in p.all()] == [("asha rao", "asha@example.com"), ("Rohan Mehta", "rohan@example.com")] and len(told) == 3
    p.save("Asha R.", "asha@example.com", id=asha["id"])   # renamed in the app
    assert [i["name"] for i in People(tmp_path / "people.json").all()] == ["Asha R.", "Rohan Mehta"]
    for name, mail in (("", "a@example.com"), ("Asha", "asha at home"), ("Asha", ""), ("a@example.com", "a@example.com")):
        with pytest.raises(ValueError):
            p.save(name, mail)
    p.remove([asha["id"]])
    assert [i["name"] for i in p.all()] == ["Rohan Mehta"]
    (tmp_path / "people.json").write_text("{broken", encoding="utf-8")
    assert People(tmp_path / "people.json").all() == []


def test_who_is_meant(tmp_path):
    p = People(tmp_path / "people.json")
    for name, mail in (("Rohan Mehta", "rohan@example.com"), ("Priya Nair", "priya@example.com"), ("Mum", "mum@example.com"), ("Professor Iyer", "iyer@example.com")):
        p.save(name, mail)
    for said, name in (("Rohan", "Rohan Mehta"), ("rohan mehta", "Rohan Mehta"), ("रोहन", "Rohan Mehta"), ("my mum", "Mum"), ("Priya ji", "Priya Nair"), ("प्रिया को", "Priya Nair"), ("professor iyer", "Professor Iyer")):
        assert [i["name"] for i in p.find(said)] == [name], said
    assert p.find("Vikram") == [] and p.find("") == []
    p.save("Rohan Shah", "r.shah@example.com")
    assert {i["name"] for i in p.find("Rohan")} == {"Rohan Mehta", "Rohan Shah"} and [i["name"] for i in p.find("Rohan Shah")] == ["Rohan Shah"]


@pytest.mark.parametrize("fact, person", [
    ("Rohan's mail ID is rohan@example.com", ("Rohan", "rohan@example.com")), ("priya nair's email is priya@example.com.", ("Priya Nair", "priya@example.com")),
    ("रोहन का मेल आईडी rohan@example.com है", ("रोहन", "rohan@example.com")), ("Rohan's mail id is rohan at example dot com", ("Rohan", "rohan@example.com")),
    ("my mail ID is asha@example.com", None), ("the spare key is with Rohan", None), ("Rohan likes tea", None)])
def test_what_is_about_a_mail_id(fact, person):
    assert as_person(fact) == person


async def test_a_name_is_enough_and_your_usual_mail_id_is_not_asked_for(world, pc, ctx):  # noqa: F811
    ctx.settings = Settings(ctx.cfg, ctx.people._file.with_name("settings.json"))
    old = ctx.cfg.get("mail.from", "")
    ctx.settings.change("mail.from", "work.me@gmail.com")
    try:
        ctx.people.save("Rohan Mehta", "rohan@example.com")
        said = await world.say("mail Rohan that I'll be there on Saturday at 5", [call("write_mail", to="Rohan", **MAIL)])
        assert world.asked == ['Send the mail, "Saturday", to Rohan Mehta, rohan@example.com from work.me@gmail.com?'] and said[-1] == "Sent."   # one question, and nothing about which mail ID
        assert opened(pc) == [{"authuser": "work.me@gmail.com", "view": "cm", "fs": "1", "tf": "cm", "to": "rohan@example.com", "su": "Saturday", "body": MAIL["body"]}]
        # another one, just for this mail
        world.asked.clear()
        await world.say("mail Rohan from me@gmail.com that I'm late", [call("write_mail", to="Rohan", sender="me@gmail.com", **MAIL)])
        assert opened(pc)[-1]["authuser"] == "me@gmail.com" and len(world.asked) == 1
        # no means no
        world.answer = False
        before = pc.did.count("press ctrl+enter")
        assert "not sent" in (await world.say("mail Rohan that I'll come", [call("write_mail", to="Rohan", **MAIL)]))[-1] and pc.did.count("press ctrl+enter") == before
    finally:
        ctx.cfg.set("mail.from", old)


async def test_an_unknown_name_is_asked_for_once_and_then_remembered(world, pc, ctx):  # noqa: F811
    old = ctx.cfg.get("mail.from", "")
    ctx.cfg.set("mail.from", "me@gmail.com")
    try:
        said = await world.say("mail Vikram that I'll be late", [call("write_mail", to="vikram@gmail.com", **MAIL)])   # the AI made that address up
        assert said == ["I don't have a mail ID for Vikram yet. What is it?"] and opened(pc) == [] and world.asked == []
        said = await world.say("vikram dot s at example dot com", [call("mail_to", address="vikram.s@example.com")])
        assert opened(pc)[0]["to"] == "vikram.s@example.com" and len(world.asked) == 1 and said[-1] == "Sent. And I'll remember Vikram's mail ID."
        assert [(p["name"], p["mail"]) for p in ctx.people.all()] == [("Vikram", "vikram.s@example.com")]
        world.asked.clear()
        await world.say("mail Vikram again that I'm here", [call("write_mail", to="Vikram", **MAIL)])
        assert opened(pc)[-1]["to"] == "vikram.s@example.com" and len(world.asked) == 1
        # an address that wasn't sent to isn't saved
        world.answer = False
        await world.say("mail Neha that I'll be late", [call("write_mail", to="Neha", **MAIL)])
        await world.say("neha@example.com", [call("mail_to", address="neha@example.com")])
        assert len(ctx.people.all()) == 1
    finally:
        ctx.cfg.set("mail.from", old)


async def test_two_people_with_that_name(world, pc, ctx):  # noqa: F811
    ctx.people.save("Rohan Mehta", "rohan@example.com"), ctx.people.save("Rohan Shah", "shah@example.com")
    said = await world.say("mail Rohan that I'll come", [call("write_mail", to="Rohan", **MAIL)], ["Rohan Mehta or Rohan Shah?"])
    assert "Rohan Mehta" in said[0] and "Rohan Shah" in said[0] and opened(pc) == [] and world.asked == []


async def test_saving_and_deleting_people_by_voice(world, ctx):  # noqa: F811
    said = await world.say("remember that Priya's mail ID is priya@example.com", [call("remember", fact="Priya's mail ID is priya@example.com")])
    assert [(p["name"], p["mail"]) for p in ctx.people.all()] == [("Priya", "priya@example.com")] and "Priya" in said[0] and world.asked == []
    await world.say("save priya's mail as priya.n@example.com", [call("save_person", name="Priya", mail_id="priya.n@example.com")])
    assert world.asked == ["Priya has priya@example.com now. Change it to priya.n@example.com?"] and ctx.people.all()[0]["mail"] == "priya.n@example.com"
    # an address that you never said isn't saved
    await world.say("save Rohan's mail", [call("save_person", name="Rohan", mail_id="rohan@gmail.com")], ["What is it?"])
    assert len(ctx.people.all()) == 1
    world.asked.clear()
    await world.say("delete Priya from my people", [call("forget_person", name="Priya")])
    assert world.asked == ["Delete Priya with priya.n@example.com from the list?"] and ctx.people.all() == []


async def test_the_usual_mail_id_by_voice(world, ctx, tmp_path):  # noqa: F811
    old = ctx.cfg.get("mail.from", "")
    ctx.settings = Settings(ctx.cfg, tmp_path / "settings.json")
    try:
        await world.say("always send my mails from me@gmail.com", [call("usual_mail_id", mail_id="me@gmail.com")])
        assert ctx.mail_ids.usual == "me@gmail.com" and json.loads((tmp_path / "settings.json").read_text(encoding="utf-8")) == {"mail.from": "me@gmail.com"}
        for bad in ("not a mail ID", "a@example.com, b@example.com"):
            with pytest.raises(ValueError):
                ctx.settings.change("mail.from", bad)
        ctx.settings.change("mail.from", "")
        assert ctx.mail_ids.usual == ""
    finally:
        ctx.cfg.set("mail.from", old)
