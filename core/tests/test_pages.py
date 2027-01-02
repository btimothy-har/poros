"""The pages: who sees them, what each shows, and what their service does not do. All rows are
invented."""

import json
import os
import subprocess
import sys
import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from importlib import reload

import pytest
from django.contrib.auth.models import User
from django.test import Client, override_settings

from poros.project import pages_settings
from poros.thinking.models import (
    Claim,
    Conversation,
    Lookup,
    Message,
    Note,
    Submission,
    Thesis,
    Turn,
    Update,
    Verdict,
    Version,
)
from poros.thinking.pages.messages import SHOWN_CHARACTERS
from poros.thinking.wakes import MOST_TURNS
from poros.trading.models import Plan
from poros.warehouse.identity.models import Code, Security

MOMENT = datetime(2027, 1, 4, 15, tzinfo=UTC)
PASS_HASH = "a0" * 32
PASSWORD = "an-invented-password"


@pytest.fixture(autouse=True)
def served(db: None) -> Iterator[None]:  # noqa: ARG001
    """The pages' service, with its own settings."""
    own = {
        name: getattr(pages_settings, name)
        for name in (
            "ROOT_URLCONF",
            "MIDDLEWARE",
            "TEMPLATES",
            "SECURE_CSP",
            "LOGIN_URL",
            "LOGIN_REDIRECT_URL",
            "SESSION_COOKIE_NAME",
            "CSRF_COOKIE_NAME",
        )
    }
    hosts = [*pages_settings.ALLOWED_HOSTS, "testserver"]
    with override_settings(**own, ALLOWED_HOSTS=hosts):
        yield


@pytest.fixture
def reader() -> Client:
    """A person who has logged in."""
    client = Client()
    client.force_login(User.objects.create_user("reader", password=PASSWORD))
    return client


def turn_of(seat: str, *, number: int = 1, given: str = "An invented update") -> Turn:
    version, _ = Version.objects.get_or_create(
        seat=seat,
        number=number,
        defaults={
            "model": f"model-of-{seat}",
            "effort": "low",
            "resume": True,
            "prompt": f"The invented prompt of {seat}",
        },
    )
    return Turn.objects.create(
        update=Update.objects.create(seat=seat, text="Invented"),
        conversation=Conversation.objects.create(id=uuid.uuid4()),
        version=version,
        pass_hash=PASS_HASH if not Turn.objects.exists() else uuid.uuid4().hex,
        state=Turn.State.ENDED,
        ended_at=MOMENT,
        steps=3,
        given=given,
    )


def thesis_of(turn: Turn, view: str, **fields: object) -> Thesis:
    return Thesis.objects.create(
        seat=turn.version.seat,
        turn=turn,
        security_id=1,
        written_at=MOMENT,
        view=view,
        wrong_if=f"What would prove wrong: {view}",
        **fields,
    )


def claim_of(thesis: Thesis, statement: str, due: date) -> Claim:
    return Claim.objects.create(
        thesis=thesis, statement=statement, due=due, probability=Decimal("0.6500")
    )


@pytest.fixture
def rows() -> dict[str, int]:
    """A writer's thesis that replaced an earlier one, with a claim in each state, and a judge."""
    Security.objects.create(id=1, admitted_at=MOMENT)
    Code.objects.create(security_id=1, code="INVENTED", since=MOMENT)
    writing = turn_of("writer")
    judging = turn_of("judge")
    today = datetime.now(UTC).date()
    old = thesis_of(writing, "The first invented view")
    thesis = thesis_of(
        writing,
        "The invented view",
        replaces=old,
        price_assumes="An invented assumption",
        horizon=date(2027, 6, 30),
    )
    claim_of(thesis, "An open claim", today + timedelta(days=30))
    claim_of(thesis, "A later claim that waits", today - timedelta(days=3))
    claim_of(thesis, "An older claim that waits", today - timedelta(days=9))
    ruled = claim_of(thesis, "A ruled claim", today - timedelta(days=5))
    Verdict.objects.create(
        claim=ruled,
        seat="judge",
        turn=judging,
        ruled_at=MOMENT + timedelta(days=2),
        outcome=Verdict.Outcome.DID_NOT,
        evidence="The invented evidence",
    )
    Note.objects.create(seat="writer", text="A standing invented note", written_turn=writing)
    Note.objects.create(
        seat="writer",
        text="A struck invented note",
        written_turn=writing,
        struck_turn=writing,
        struck_at=MOMENT,
        reason="An invented reason",
    )
    plan = Plan.objects.create(
        seat="writer",
        security_id=1,
        thesis="The invented thesis of a plan",
        conviction=Plan.Conviction.LOW,
        horizon=5,
        entry_good_for=2,
        target=Decimal("12.5"),
    )
    Submission.objects.create(plan=plan, turn=writing)
    Lookup.objects.create(
        turn=writing,
        security=1,
        part=["General", "Invented"],
        asked_at=MOMENT,
        reason="an invented failure",
    )
    return {"writing": writing.id, "judging": judging.id, "old": old.id, "thesis": thesis.id}


def page(client: Client, path: str) -> str:
    answer = client.get(path)
    assert answer.status_code == 200, path
    return answer.content.decode()


def in_order(html: str, *texts: str) -> None:
    places = [html.index(text) for text in texts]
    assert places == sorted(places), texts


def test_without_a_login_every_page_answers_with_the_way_to_it(rows: dict[str, int]) -> None:
    for path in (
        "/",
        "/theses/",
        f"/theses/{rows['thesis']}/",
        "/waiting/",
        f"/turns/{rows['writing']}/",
    ):
        answer = Client().get(path)
        assert answer.status_code == 302, path
        assert answer.headers["Location"] == f"/login/?next={path}"
        assert b"invented" not in answer.content.lower()


def test_the_logins_form_lets_a_person_in() -> None:
    User.objects.create_user("reader", password=PASSWORD)
    client = Client(enforce_csrf_checks=True)
    page(client, "/login/?next=/theses/")
    form = {
        "username": "reader",
        "password": PASSWORD,
        "next": "/theses/",
        "csrfmiddlewaretoken": client.cookies[pages_settings.CSRF_COOKIE_NAME].value,
    }
    answer = client.post("/login/", form)
    assert (answer.status_code, answer.headers["Location"]) == (302, "/theses/")
    page(client, "/theses/")


@pytest.mark.usefixtures("rows")
def test_the_seats_page(reader: Client) -> None:
    turn_of("writer", number=2)
    html = page(reader, "/")
    for text in (
        "writer",
        "judge",
        "model-of-writer",
        "<dt>Effort</dt><dd>low</dd>",
        "<dt>Resume</dt><dd>yes</dd>",
        "<dt>Recorded</dt>",
        "The invented prompt of writer",
        "A standing invented note",
    ):
        assert text in html
    in_order(html.split("<h2>writer</h2>")[1], "Version 2", "Version 1")
    newest = Turn.objects.latest("id").id
    assert f'href="/turns/{newest}/"' in html
    assert "A struck invented note" not in html


def test_the_theses_page(reader: Client, rows: dict[str, int]) -> None:
    html = page(reader, "/theses/")
    # Written at one moment, so the later ID comes first.
    in_order(html, f'href="/theses/{rows["thesis"]}/"', f'href="/theses/{rows["old"]}/"')
    for text in (
        '<td data-label="Seat">writer</td>',
        '<td data-label="Security">1 · INVENTED</td>',
        '<td data-label="Written">2027-01-04</td>',
        '<td data-label="Open">1</td>',
        '<td data-label="Due" class="due">2</td>',
        '<td data-label="Ruled">1</td>',
        f'by <a href="/theses/{rows["thesis"]}/">',
    ):
        assert text in html


def test_a_thesis_page(reader: Client, rows: dict[str, int]) -> None:
    html = page(reader, f"/theses/{rows['thesis']}/")
    in_order(html, "An open claim", "Open.", "A later claim that waits", "Due, and waits")
    in_order(html, "A ruled claim", "Verdict: did_not", "by judge", "The invented evidence")
    for text in (
        "The invented view",
        "What would prove wrong: The invented view",
        "probability 0.65<",
        "2027-01-06 15:00 UTC",
        f'href="/turns/{rows["writing"]}/"',
        f'href="/turns/{rows["judging"]}/"',
        f'href="/theses/{rows["old"]}/"',
    ):
        assert text in html
    in_order(html, "<dt>Horizon</dt><dd>2027-06-30<", "An invented assumption", "The invented view")
    # It is from before the two were asked for.
    old = page(reader, f"/theses/{rows['old']}/")
    assert f'href="/theses/{rows["thesis"]}/"' in old
    in_order(
        old, "<dd>Not asked for when", "<h2>What the price assumes", '<p class="quiet">Not asked'
    )


def test_the_claims_that_wait(reader: Client, rows: dict[str, int]) -> None:
    html = page(reader, "/waiting/")
    in_order(html, "An older claim that waits", "A later claim that waits")
    assert "An open claim" not in html and "A ruled claim" not in html
    assert f'href="/theses/{rows["thesis"]}/"' in html


@pytest.mark.usefixtures("rows")
def test_a_claim_that_waits_shows_its_turns_and_when_it_is_given_up(reader: Client) -> None:
    claim = Claim.objects.get(statement="An older claim that waits")
    assert "No turn yet." in page(reader, "/waiting/")
    numbers = []
    for day in range(1, MOST_TURNS + 1):
        turn = turn_of("judge")
        turn.update.claim = claim
        turn.update.woken_on = date(2027, 1, day)
        turn.update.save()
        numbers.append(turn.id)
        html = page(reader, "/waiting/")
        card = html.split("An older claim that waits")[1].split('<div class="card">')[0]
        assert ("Given up." in card) is (day == MOST_TURNS)
        assert ("Waits." in card) is (day < MOST_TURNS)
    assert all(f'href="/turns/{number}/"' in card for number in numbers)


def test_a_seats_version_shows_what_wakes_it_and_a_turn_what_woke_it(
    reader: Client, rows: dict[str, int]
) -> None:
    claim = Claim.objects.get(statement="An older claim that waits")
    turn = turn_of("judge", number=2)
    assert "<dt>Wakes on</dt><dd>a person alone</dd>" in page(reader, "/")
    assert "<dt>Woken by</dt><dd>a person</dd>" in page(reader, f"/turns/{turn.id}/")
    turn.update.woken_on = date(2027, 1, 1)
    turn.update.save()
    assert "<dt>Woken by</dt><dd>the day's prices</dd>" in page(reader, f"/turns/{turn.id}/")
    turn.update.claim = claim
    turn.update.save()
    html = page(reader, f"/turns/{turn.id}/")
    assert f'claim {claim.id} of <a href="/theses/{rows["thesis"]}/">' in html
    Version.objects.create(
        seat="woken",
        number=1,
        model="m",
        effort="low",
        resume=False,
        prompt="p",
        wakes_on=["day", "claim"],
    )
    assert "<dt>Wakes on</dt><dd>day, claim</dd>" in page(reader, "/")


def test_a_turns_page(reader: Client, rows: dict[str, int]) -> None:
    turn = Turn.objects.get(id=rows["writing"])
    long = "\n".join(f"line {number} of an invented result" for number in range(200))
    lines = [
        '{"type": "assistant", "message": {"content": [{"type": "text", "text": "I will look"}]}}',
        '{"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t1",'
        ' "name": "Bash", "input": {"command": "echo invented-command"}}]}}',
        json.dumps(
            {
                "type": "user",
                "message": {"content": [{"type": "tool_result", "content": long}]},
            }
        ),
        '{"type": "a_new_kind", "said": "something"}',
        '{"type": "assistant", "message": "not the shape"}',
        "no JSON at all",
        r'{"type": "result", "subtype": "success", "result": "half a pair \ud800"}',
    ]
    for number, line in enumerate(lines, start=1):
        Message.objects.create(turn=turn, number=number, kind="any", line=line)
    html = page(reader, f"/turns/{turn.id}/")
    in_order(html, "I will look", "tool call: Bash", "echo invented-command", "tool result")
    # The start is shown, and the whole is behind a click.
    before, whole = html.split("The whole, ", 1)
    assert "line 0 of an invented result" in before
    assert "line 199 of an invented result" not in before
    assert "line 199 of an invented result" in whole.split("</details>")[0]
    for text in (
        "a_new_kind",
        "not the shape",
        "no JSON at all",
        "half a pair ?",
        "An invented update",
        "writer, version 1 (model-of-writer, low)",
        "ended",
        "The invented thesis of a plan",
        "<dd>12.5</dd>",
        "A standing invented note",
        "An invented reason",
        f'Thesis <a href="/theses/{rows["thesis"]}/">',
        "General › Invented",
        "an invented failure",
    ):
        assert text in html, text
    assert "Verdict <strong>did_not</strong>" in page(reader, f"/turns/{rows['judging']}/")
    assert PASS_HASH not in html


def test_nothing_but_reading_and_the_login_is_answered(
    reader: Client, rows: dict[str, int]
) -> None:
    for path in ("/", "/theses/", f"/turns/{rows['writing']}/", "/login/", "/seats/notes"):
        for method in ("head", "post", "put", "patch", "delete", "options"):
            if method == "post" and path == "/login/":
                continue
            assert getattr(reader, method)(path).status_code == 405, (method, path)


def test_the_agents_paths_are_not_served(reader: Client) -> None:
    for path in ("/seats/notes", "/seats/theses", "/api/plans", "/api/docs", "/admin/"):
        assert reader.get(path).status_code == 404, path


def test_what_looks_like_a_secret_is_masked(reader: Client) -> None:
    invented = (
        "sk-ant-oat01-inventedinventedinvented",
        "Bearer inventedinventedinvented",
        "https://example.invalid/a?api_token=inventedkey&fmt=json",
        "postgresql://poros:inventedword@postgres/poros",
    )
    turn = turn_of("writer", given=" ".join(invented))
    Message.objects.create(turn=turn, number=1, kind="text", line=" ".join(invented))
    Note.objects.create(seat="writer", text=" ".join(invented), written_turn=turn)
    html = page(reader, f"/turns/{turn.id}/") + page(reader, "/")
    assert "sk-ant" not in html
    assert "inventedinvented" not in html
    assert "inventedkey" not in html
    assert "inventedword" not in html
    assert "Bearer [masked]" in html
    assert "api_token=[masked]&amp;fmt=json" in html


@pytest.mark.parametrize(
    ("secret", "shown"),
    [
        ("postgresql://poros:inventedword@postgres/poros", "postgresql://poros:inventedword"),
        ("Bearer inventedinventedinvented", "Bearer inventedinvent"),
        ("sk-ant-oat01-inventedinvented", "sk-ant-oat01"),
    ],
)
def test_a_secret_that_a_cut_goes_through_is_masked(
    reader: Client, secret: str, shown: str
) -> None:
    # The cut falls right after what `shown` holds, which alone has not the shape of a secret.
    given = "x" * (SHOWN_CHARACTERS - len(shown) - 1) + f" {secret} and more"
    turn = turn_of("writer", given=given)
    html = page(reader, f"/turns/{turn.id}/")
    assert "The whole, " in html
    assert "inventedword" not in html
    assert "inventedinvent" not in html
    assert "sk-ant" not in html


def test_a_masked_page_says_its_own_length(reader: Client) -> None:
    turn = turn_of("writer", given="https://example.invalid/a?api_token=inventedkey&fmt=json")
    answer = reader.get(f"/turns/{turn.id}/")
    assert b"api_token=[masked]" in answer.content
    assert answer.headers["Content-Length"] == str(len(answer.content))


def test_no_page_may_load_from_another_host(reader: Client) -> None:
    answer = reader.get("/")
    policy = answer.headers["Content-Security-Policy"]
    assert "default-src 'none'" in policy and "style-src 'self'" in policy
    assert "http" not in policy
    assert answer.headers["Cache-Control"] == "no-store"
    assert reader.get("/style.css").headers["Content-Type"].startswith("text/css")
    assert Client().get("/style.css").status_code == 200


@pytest.fixture
def named(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The settings as `POROS_PAGES_ORIGIN` makes them."""
    monkeypatch.setenv("POROS_PAGES_ORIGIN", "https://Pages.invalid:8443")
    reload(pages_settings)
    with override_settings(
        ALLOWED_HOSTS=pages_settings.ALLOWED_HOSTS,
        CSRF_TRUSTED_ORIGINS=pages_settings.CSRF_TRUSTED_ORIGINS,
    ):
        yield
    monkeypatch.delenv("POROS_PAGES_ORIGIN")
    reload(pages_settings)


@pytest.mark.usefixtures("named")
def test_the_pages_answer_for_the_one_other_origin_that_is_set() -> None:
    User.objects.create_user("reader", password=PASSWORD)
    client = Client(enforce_csrf_checks=True, headers={"Host": "pages.invalid:8443"})
    page(client, "/login/")
    form = {
        "username": "reader",
        "password": PASSWORD,
        "csrfmiddlewaretoken": client.cookies[pages_settings.CSRF_COOKIE_NAME].value,
    }
    other = client.post("/login/", form, headers={"Origin": "https://other.invalid:8443"})
    assert other.status_code == 403
    # Over plain HTTP, as it comes from what ends TLS in front.
    answer = client.post("/login/", form, headers={"Origin": "https://pages.invalid:8443"})
    assert answer.status_code == 302
    page(client, "/theses/")
    assert client.get("/theses/", headers={"Host": "other.invalid"}).status_code == 400


def test_without_that_setting_the_other_host_is_refused() -> None:
    with override_settings(ALLOWED_HOSTS=pages_settings.ALLOWED_HOSTS):
        assert Client().get("/login/", headers={"Host": "pages.invalid"}).status_code == 400


def test_the_service_does_not_start_without_a_signing_key_of_its_own() -> None:
    environment = {k: v for k, v in os.environ.items() if k != "DJANGO_SETTINGS_MODULE"}
    for key, starts in (("", False), ("short", False), ("invented-" * 8, True)):
        run = subprocess.run(
            [sys.executable, "-c", "import poros.project.pages_wsgi"],
            env={**environment, "POROS_PAGES_SECRET_KEY": key},
            capture_output=True,
            text=True,
            check=False,
        )
        assert (run.returncode == 0) is starts, run.stderr
