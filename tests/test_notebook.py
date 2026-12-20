"""The notebook: what you ask Jarvis to remember, facts about you, and who gets to see them."""
from datetime import date

import pytest

from brain import intents
from brain.persona import system_prompt
from tests.test_agent import World, call
from tools import notebook
from tools.notebook import Notebook


@pytest.fixture
async def world(cfg, ctx):
    w = World(cfg, ctx)
    w.brain.private = lambda: w.chat.private
    yield w
    w.gate.close()


def test_dates_and_ages():
    assert {str(notebook.as_date(t)) for t in ("14th june 2001", "June 14, 2001", "14/06/2001", "2001-06-14", "the 14 of June 2001")} == {"2001-06-14"}
    assert notebook.as_date("soon") is None and notebook.as_date("31/02/2001") is None
    assert notebook.age(date(2001, 6, 14), date(2026, 12, 20)) == (25, 176) and notebook.age(date(2001, 6, 14), date(2026, 6, 14)) == (25, 0)
    assert notebook.age(date(2004, 2, 29), date(2026, 2, 28)) == (21, 1)


@pytest.mark.parametrize("fact, expected", [
    ("my birthday is 14th June 2001", ("Birthday", "14th June 2001")), ("My name is Asha Rao.", ("Name", "Asha Rao")), ("mera naam Asha hai", ("Name", "Asha")), ("मेरा जन्मदिन 14 जून 2001 है", ("Birthday", "14 जून 2001")),
    ("the spare key is with Rohan", ("", "The spare key is with Rohan")), ("my college is City College, Pune", ("College", "City College, Pune"))])
def test_a_sentence_becomes_an_entry(fact, expected):
    assert notebook.split(fact) == expected


def test_it_is_kept_changed_and_survives_a_restart(tmp_path):
    n = Notebook(tmp_path / "n.json")
    n.save("14th june 2001", "birthday"), n.save("The spare key is with Rohan"), n.save("the spare key is with rohan")
    assert [(i["about"], i["text"]) for i in n.all()] == [("Birthday", "14 June 2001"), ("", "the spare key is with rohan")]
    n.save("15 June 2001", "Birthday")
    again = Notebook(tmp_path / "n.json")
    assert again.get("birthday") == "15 June 2001" and len(again.all()) == 2 and again.contents() == "Birthday, and 1 thing they asked you to remember"
    again.remove([again.all()[0]["id"]])
    assert [i["text"] for i in Notebook(tmp_path / "n.json").all()] == ["the spare key is with rohan"]
    (tmp_path / "n.json").write_text("{broken", encoding="utf-8")
    assert Notebook(tmp_path / "n.json").all() == []


@pytest.mark.parametrize("text", ["my password is sunflower", "card 4111 1111 1111 1111", "the PIN is 4821", "मेरा पासवर्ड सूरज है"])
async def test_passwords_stay_out(world, ctx, text):
    said = await world.say(f"remember that {text}")
    assert "password" in said[0].lower() and ctx.notebook.all() == []
    with pytest.raises(ValueError):
        ctx.notebook.save(text)


async def test_remember_and_ask_again(world, ctx):
    assert await world.say("Remember that the spare key is with Rohan") == ["I'll remember that."] and world.brain.requests == []
    assert await world.say("remember my birthday is 14th June 2001") == ["I'll remember that."]
    said = await world.say("when is my birthday?", ["On the fourteenth of June."])
    seen = world.brain.requests[0]["messages"]
    assert said == ["On the fourteenth of June."] and "Birthday: 14 June 2001 (they are" in seen[-1]["content"] and world.chat.private
    await world.say("who has my spare key?", ["Rohan."])
    assert "The spare key is with Rohan" in world.brain.requests[0]["messages"][-1]["content"]


async def test_the_ai_knows_what_there_is_but_not_what_it_says(world, ctx):
    ctx.notebook.save("14 June 2001", "Birthday"), ctx.notebook.save("City College", "College")
    await world.say("tell me a joke", ["Knock knock."])
    everything = str(world.brain.requests[0]["messages"])
    assert "Birthday, College" in everything and "2001" not in everything and "City College" not in everything and not world.chat.private


async def test_forgetting_needs_a_yes_and_names_the_entry(world, ctx):
    ctx.notebook.save("City College", "College"), ctx.notebook.save("The spare key is with Rohan")
    world.answer = False
    await world.say("forget where the spare key is", [call("forget", what="spare key")])
    assert world.asked == ["Delete this from my notebook: The spare key is with Rohan?"] and len(ctx.notebook.all()) == 2
    world.answer = True
    assert await world.say("forget my college", [call("forget", what="college")]) == ["Forgotten."] and [i["about"] for i in ctx.notebook.all()] == [""]
    await world.say("forget the elephant", [call("forget", what="elephant")], ["It isn't in there."])
    assert "isn't in my notebook" in world.brain.requests[1]["messages"][-1]["content"]


async def test_your_name_signs_your_mails(world, ctx, pc):
    ctx.notebook.save("Asha Rao", "Name")
    from tools import letters
    await world.say("mail rohan@example.com that I'm late", [call("write_mail", to="rohan@example.com", subject="Late", body="Hi,\n\nI'm late.\n\nBest regards,\n[Your Name]")])
    assert ctx.draft.body.endswith("Best regards,\nAsha Rao") and isinstance(ctx.draft, letters.Draft)


@pytest.mark.parametrize("text", ["remember to call mum", "remember when we met?", "remember my face", "do you remember me", "remind me to drink water"])
def test_other_kinds_of_remembering(ctx, text):
    assert not any(c.name == "remember" for c in intents.match(text, ctx))


@pytest.mark.parametrize("text, looks", [
    ("how old am I?", True), ("what's my name", True), ("मेरा नाम क्या है?", True), ("meri umar kitni hai", True), ("which college did I go to?", True), ("what do you know about me?", True), ("what did I ask you to remember", True),
    ("what's the weather", False), ("open my downloads", False), ("what time is it", False), ("what's my battery level", False), ("who won the match", False)])
def test_questions_about_yourself_look_in_the_notebook_first(ctx, text, looks):
    for about, fact in (("Name", "Asha Rao"), ("Birthday", "14 June 2001"), ("College", "City College")):
        ctx.notebook.save(fact, about)
    assert [c.name for c in intents.first_look(text, ctx)] == (["recall"] if looks else [])


def test_an_empty_notebook_changes_nothing(cfg):
    assert "notebook for the user" not in system_prompt(cfg) and "It holds: Name" in system_prompt(cfg, "Name")


async def test_nobody_reads_or_writes_it_on_the_lock_screen(world, ctx, pc):
    ctx.notebook.save("14 June 2001", "Birthday")
    pc.locked = True
    said = await world.say("when is my birthday?", ["I can't tell you that now."])
    await world.say("remember that the door code is with Rohan", ["Not now."])
    assert "2001" not in str(world.brain.requests) + str(said) and len(ctx.notebook.all()) == 1
