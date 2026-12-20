"""The list of documents Jarvis wrote or changed, shown in the app."""
from tools.library import Library


def test_newest_first_one_entry_per_file_and_whether_it_is_still_there(tmp_path):
    clock = iter([1.0, 2.0, 3.0]).__next__
    lib = Library(tmp_path / "documents.json", clock=clock)
    a = tmp_path / "Tea.docx"
    a.write_bytes(b"x")
    lib.add(a, "written", words=300, about="Tea", nothing="")
    lib.add(tmp_path / "Gone.txt", "created")
    lib.add(tmp_path / "TEA.DOCX", "edited")          # the same file: Windows ignores case in names
    entries = lib.all()
    assert [(e["name"], e["how"], e["at"]) for e in entries] == [("TEA.DOCX", "edited", 3.0), ("Gone.txt", "created", 2.0)]
    assert [e["exists"] for e in entries] == [True, False]
    assert entries[1]["kind"] == "txt" and "nothing" not in Library(tmp_path / "documents.json").all()[1]


def test_listeners_hear_of_new_entries_and_forget_works(tmp_path):
    lib = Library(tmp_path / "documents.json")
    heard = []
    lib.listeners += [heard.append, lambda e: 1 / 0]   # a broken listener is harmless
    lib.add(tmp_path / "a.md", "created")
    assert [e["name"] for e in heard] == ["a.md"]
    lib.forget(str(tmp_path / "A.md"))
    assert lib.all() == []


def test_a_damaged_list_is_ignored(tmp_path):
    (tmp_path / "documents.json").write_text("[{oops", encoding="utf-8")
    lib = Library(tmp_path / "documents.json")
    assert lib.all() == []
    lib.add(tmp_path / "a.md", "created")
    assert [e["name"] for e in lib.all()] == ["a.md"]


def test_only_the_newest_200_are_kept(tmp_path):
    lib = Library(tmp_path / "documents.json")
    for n in range(205):
        lib.add(tmp_path / f"{n}.txt", "created")
    entries = lib.all()
    assert len(entries) == 200 and entries[0]["name"] == "204.txt" and entries[-1]["name"] == "5.txt"
