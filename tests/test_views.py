"""The views: the human's own words (--his), the closing replies (--replies), a compaction window,
and the size line that says what each would print.

fixtures_cc_views.jsonl holds real records of a Claude Code desktop session of December 2026 (their
keys and wrappers as Claude Code wrote them), with their text replaced and paths and ids changed:
a typed message with reply markers and quoted lines, reasoning, a tool call and its result, a message
typed while the assistant worked (a queued_command attachment), a background job's report delivered
mid-turn, a skill body loaded by a tool call, a scheduled ping, a background job's report and a
message from another session as turns of their own, a slash command with its skill body, a
compaction, a message with an image and an app note, a shell command typed into the app, the app's
own retry, and an interruption. fixtures_cc_views_old.jsonl holds records of an older Claude Code
(2.1.74), whose lines carry no `origin`, `turnOrigin` or `isMeta` on a scheduled ping.
Run: python3 -m pytest tests/"""

import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "ccdistill"
FIX = Path(__file__).resolve().parent / "fixtures_cc_views.jsonl"
FIX_OLD = Path(__file__).resolve().parent / "fixtures_cc_views_old.jsonl"
SID = "5a1e0000-0000-4000-8000-00000000c0de"
OLD_SID = "01d00000-0000-4000-8000-0000000001d0"


def load():
    loader = importlib.machinery.SourceFileLoader("ccdistill_views", str(SCRIPT))
    spec = importlib.util.spec_from_loader("ccdistill_views", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


cd = load()


@pytest.fixture(autouse=True)
def no_live_cache(tmp_path, monkeypatch):
    """The size cache is written under a throwaway folder, never the user's own."""
    monkeypatch.setattr(cd, "_SIZE_CACHE", tmp_path / "cache" / "sizes.json")


@pytest.fixture
def home(tmp_path):
    h = tmp_path / "home"
    proj = h / ".claude" / "projects" / "-work-proj"
    proj.mkdir(parents=True)
    shutil.copy(FIX, proj / f"{SID}.jsonl")
    shutil.copy(FIX_OLD, proj / f"{OLD_SID}.jsonl")
    return h


def run(home, *args):
    env = dict(os.environ, HOME=str(home))
    env.pop("CCDISTILL_ARCHIVE_ROOTS", None)
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, env=env,
                          cwd=str(home))


def sections(text):
    """[(heading, body)] of a --raw brief."""
    out = []
    for block in ("\n" + text).split("\n### ")[1:]:
        head, _, body = block.partition("\n")
        out.append((head, body.strip()))
    return out


def pieces(path=FIX):
    return cd.cc_pass([str(path)])["pieces"]


# ---- whose words ---------------------------------------------------------------------------

def test_his_words_are_what_he_typed_and_nothing_else(home):
    r = run(home, SID, "--his", "--raw")
    assert r.returncode == 0, r.stderr
    got = sections(r.stdout)
    assert [h for h, _ in got] == ["User"] * 7
    assert [b for _, b in got] == [
        "Good. Can it also dim at 22:30?\n\nYes, Sunday works.",
        "Also keep the hall lamp out of it.",          # typed while the assistant worked (queued_command)
        "/zoom-out Ultrathink",                       # a slash command, as he typed it
        "Here is the screen, the button is cut off.",  # the image and the app's note left out
        "! ls ~/work",                                # a shell command typed into the app, its output left out
        "Make the poster wider.",
        "Wider, but keep the margins.",
    ]
    for not_his in ("keepwarm", "task-notification", "Another Claude", "Base directory", "Try again",
                    "interrupted", "system-reminder", "<!--", "Reading the schedule"):
        assert not_his not in r.stdout


def test_quotes_keeps_the_quoted_lines_but_never_the_markers(home):
    r = run(home, SID, "--his", "--quotes", "--raw")
    body = sections(r.stdout)[0][1]
    assert body == ("> The lamp schedule now ends at 23:00.\n\nGood. Can it also dim at 22:30?\n\n"
                    "> Shall I move the backup to Sunday?\nYes, Sunday works.")
    assert "> Reading the schedule first." in sections(r.stdout)[1][1]


def test_a_quoted_line_inside_a_code_fence_is_kept():
    s = "Run this:\n```\n> out.txt\n```\n> What you said\nmine"
    assert cd._strip_quotes(s) == "Run this:\n```\n> out.txt\n```\nmine"


def test_old_lines_without_marks_are_judged_by_how_they_begin(home):
    r = run(home, OLD_SID, "--his", "--raw")
    assert [b for _, b in sections(r.stdout)] == ["How old is the last sync?"]


def test_a_queued_message_is_a_user_turn_of_the_default_brief_too(home):
    r = run(home, SID, "--raw")
    users = [b for h, b in sections(r.stdout) if h == "User"]
    assert any("Also keep the hall lamp out of it." in b for b in users)
    # a background job's report delivered mid-turn is not his and not a turn of the brief
    assert "bfixture1" not in r.stdout


def test_the_digest_shows_his_words_without_the_lines_he_quotes(tmp_path):
    msgs = cd.user_messages_since([str(FIX)], lo=None, n=20)
    assert msgs[0] == "Good. Can it also dim at 22:30? Yes, Sunday works."
    assert "Also keep the hall lamp out of it." in msgs
    assert not any(m.startswith(("[keepwarm", "Another Claude", "Try again")) for m in msgs)


# ---- closing replies ---------------------------------------------------------------------------

def test_replies_are_each_turns_last_text_headed_by_what_started_it(home):
    r = run(home, SID, "--replies", "--raw")
    assert r.returncode == 0, r.stderr
    assert sections(r.stdout) == [
        # the intermediate text, the reasoning and the tool calls are left out; so is the hidden note
        ("Claude", "Dimming at 22:30 is in, the hall lamp is left out, and the backup runs on Sunday."),
        # the ping's "..." is dropped
        ("Claude · after a background task's report", "The render finished: 12 pages, all readable."),
        ("Claude · after a message from another session", "Noted: nothing here uses the old version."),
        ("Claude", "Where we stand: the schedule is done, the poster is next."),
        ("Claude", "The button is fixed: it wraps instead of being cut."),
        ("Claude · after the app's own prompt", "API Error: Can't reach the API server"),
        ("Claude", "Done: 1,600 pixels wide, margins kept."),
    ]


def test_notes_keeps_the_links_a_reader_never_sees(home):
    r = run(home, SID, "--replies", "--notes", "--raw")
    assert '[](# "note: h1 || context: lamp schedule, backup day")' in r.stdout


def test_his_and_replies_together_are_the_dialogue_in_order(home):
    got = sections(run(home, SID, "--his", "--replies", "--raw").stdout)
    heads = [h for h, _ in got]
    # his mid-turn message comes before the reply that answers both it and the message before it
    assert heads[:3] == ["User", "User", "Claude"]
    assert got[1][1] == "Also keep the hall lamp out of it."
    # an interrupted turn has no reply; the next message's turn has one
    assert got[-3:] == [("User", "Make the poster wider."), ("User", "Wider, but keep the margins."),
                        ("Claude", "Done: 1,600 pixels wide, margins kept.")]


def test_a_view_of_an_unmarked_old_session_drops_the_pings_reply():
    got = cd.view_turns(pieces(FIX_OLD), his=True, replies=True)
    assert got[0][:2] == ("User", "How old is the last sync?")
    assert got[1][:2] == ("Claude", "Two hours.")
    assert len(got) == 2


def test_codex_pieces_give_the_same_views():
    turns = [("User", "do it", "t1"), ("Codex", "> 💭 thinking", "t2"), ("Codex", "⏺ exec: ls", "t3"),
             ("Codex", "Working on it.", "t4"), ("Codex", "⏺ exec: make", "t5"), ("Codex", "Done.", "t6")]
    got = cd.view_turns(cd._pieces_of_turns(turns), his=True, replies=True, speaker="Codex")
    assert [(r, t) for r, t, _ in got] == [("User", "do it"), ("Codex", "Done.")]


# ---- compaction windows --------------------------------------------------------------------

def test_since_and_before_the_compaction_split_his_words(home):
    after = [b for _, b in sections(run(home, SID, "--his", "--since-compaction", "--raw").stdout)]
    before = [b for _, b in sections(run(home, SID, "--his", "--before-compaction", "--raw").stdout)]
    assert after[0] == "Here is the screen, the button is cut off."
    assert before[-1] == "/zoom-out Ultrathink"
    assert len(before) + len(after) == 7


def test_a_compaction_window_reads_only_its_part_of_the_file(home, monkeypatch):
    chain = [str(FIX)]
    comps = cd.compactions(chain)
    assert len(comps) == 1
    ranges, lo, hi, bits = cd.compaction_ranges(chain, comps, since_n=1)
    start = ranges[str(FIX)][0]
    assert FIX.read_bytes()[start:].startswith(b"{") and b'"isCompactSummary":true' in FIX.read_bytes()[start:].split(b"\n")[0]
    assert lo == comps[0][0] and hi is None and bits[0].startswith("since the last compaction")


def test_the_session_id_may_follow_the_compaction_flag(home):
    r = run(home, "--since-compaction", SID, "--his", "--raw")
    assert r.returncode == 0, r.stderr
    assert sections(r.stdout)[0][1] == "Here is the screen, the button is cut off."


def test_more_compactions_than_the_session_has_is_an_error(home):
    r = run(home, SID, "--since-compaction", "2")
    assert r.returncode != 0 and "has 1 compaction" in r.stderr
    r = run(home, OLD_SID, "--since-compaction")
    assert r.returncode != 0 and "has 0 compactions" in r.stderr


def test_the_banner_says_which_view_and_which_window(home):
    r = run(home, SID, "--his", "--replies", "--since-compaction")
    assert "PARTIAL VIEW — since the last compaction" in r.stdout
    assert "the dialogue" in r.stdout


def test_options_that_need_another_are_refused(home):
    assert run(home, SID, "--quotes").returncode == 2
    assert run(home, SID, "--notes").returncode == 2
    assert run(home, SID, "--his", "--level", "user").returncode == 2


# ---- sizes -------------------------------------------------------------------------------------

def test_the_size_table_is_the_length_of_what_each_view_prints(home):
    sz = cd.cc_sizes([str(FIX)], SID)
    for args, key in ((["--his"], "his"), (["--his", "--quotes"], "his_quotes"), (["--replies"], "replies"),
                      (["--his", "--replies"], "his_replies"), ([], "whole"), (["--level", "user"], "level_user")):
        body = run(home, SID, *args, "--raw").stdout
        assert len(body) - 1 == sz[key], args          # render ends the body with one newline
    after = run(home, SID, "--since-compaction", "--raw").stdout
    assert len(after) - 1 == sz["since_compaction"]["whole"]


def test_the_header_and_sizes_and_list_give_the_sizes(home):
    r = run(home, SID)
    line = next(l for l in r.stdout.splitlines() if l.startswith("**Sizes"))
    assert "`--his`" in line and "`--his --replies`" in line and "--since-compaction" in line
    t = json.loads(run(home, SID, "--sizes", "--json").stdout)["tokens"]
    assert set(t) == {"whole", "level_user", "his", "his_quotes", "replies", "his_replies", "compactions",
                      "since_compaction"}
    assert t["compactions"] == 1 and t["his"] < t["his_quotes"] < t["whole"]
    rows = json.loads(run(home, "--list", "--json", "--project", "proj").stdout)
    assert {row["id"]: row["tokens"]["his"] for row in rows}[SID] == t["his"]


def test_a_read_from_the_end_names_the_size_command_when_nothing_is_cached(home):
    r = run(home, SID, "--last", "2")
    assert f"`ccdistill {SID} --sizes`" in r.stdout


def test_sizes_are_cached_under_the_files_size_and_time(tmp_path):
    f = tmp_path / f"{SID}.jsonl"
    shutil.copy(FIX, f)
    first = cd.cc_sizes([str(f)], SID)
    assert cd._cached_sizes(SID, [str(f)]) == first
    with open(f, "a") as fh:
        fh.write("\n")
    assert cd._cached_sizes(SID, [str(f)]) is None


# ---- the reader from the end -------------------------------------------------------------------

def test_a_marker_absent_from_the_file_is_not_searched_for_at_every_line(tmp_path, monkeypatch):
    """Each marker's last place is searched again only when the reader passes it, so the bytes the
    backward searches cover stay near the file's size, not its square."""
    f = tmp_path / "t.jsonl"
    f.write_bytes(b"".join(b'{"type":"user","n":%d}\n' % i for i in range(2000)))
    scanned = [0]
    real = cd.mmap.mmap

    class Counting:
        def __init__(self, *a, **k):
            self.m = real(*a, **k)

        def rfind(self, sub, start=0, end=None):
            end = len(self.m) if end is None else end
            hit = self.m.rfind(sub, start, end)
            if sub != b"\n":                    # a backward search covers end back to its hit, or all of it
                scanned[0] += end - (hit if hit >= 0 else start)
            return hit

        def find(self, *a):
            return self.m.find(*a)

        def __len__(self):
            return len(self.m)

        def __getitem__(self, k):
            return self.m[k]

        def __enter__(self):
            return self

        def __exit__(self, *a):
            self.m.close()

    monkeypatch.setattr(cd.mmap, "mmap", Counting)
    lines = list(cd._marked_lines_reversed(str(f), (cd._USER_MARK, cd._ASSISTANT_MARK, cd._QUEUED_MARK)))
    assert len(lines) == 2000
    assert scanned[0] < 6 * f.stat().st_size
