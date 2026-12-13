#!/usr/bin/env python3
"""Exercise the role boundaries through Wrangler's local Access context."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import socket
import subprocess
from tempfile import TemporaryDirectory
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener


PREVIEW = Path(__file__).resolve().parents[1] / "preview"
AUDIENCE = "moji-editorial-test"
ACCOUNT = "a" * 32
OTHER_ACCOUNT = "b" * 32
AUTHOR = "11111111-1111-4111-8111-111111111111"
REVIEWER = "22222222-2222-4222-8222-222222222222"
PUBLISHER = "33333333-3333-4333-8333-333333333333"
OTHER_AUTHOR = "44444444-4444-4444-8444-444444444444"
ENV = dict(os.environ, WRANGLER_SEND_METRICS="false")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


OPENER = build_opener(NoRedirect())


def http(origin, path, status, form=None, headers=None):
    data = urlencode(form).encode() if form is not None else None
    request = Request(origin + path, data, {"Origin": origin, **(headers or {})})
    try:
        response = OPENER.open(request, timeout=10)
    except HTTPError as error:
        response = error
    with response:
        body = response.read().decode()
        assert response.status == status, (path, response.status, status, body[:200])
        return body, response.headers


def free_port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


@contextmanager
def serve(config_file, config, persistence, identity=None, audience=AUDIENCE, service=False, account=ACCOUNT):
    settings = dict(config)
    if identity is not None:
        settings["access"] = {"dev": {"aud": audience, "identity": {
            "user_uuid": identity, "account_id": account, "service_token_status": service,
        }}}
    config_file.write_text(json.dumps(settings))
    port = free_port()
    origin = f"http://127.0.0.1:{port}"
    logfile = config_file.with_suffix(".log")
    with logfile.open("w") as log:
        child = subprocess.Popen([
            "wrangler", "dev", "--local", "-c", str(config_file), "--persist-to", str(persistence),
            "--ip", "127.0.0.1", "--port", str(port), "--inspector-port", str(free_port()),
        ], cwd=PREVIEW, env=ENV, stdout=log, stderr=subprocess.STDOUT)
        try:
            for _ in range(60):
                if child.poll() is not None:
                    raise RuntimeError(logfile.read_text())
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=1):
                        break
                except OSError:
                    time.sleep(0.1)
            else:
                raise RuntimeError(logfile.read_text())
            yield origin
        finally:
            child.terminate()
            try:
                child.wait(timeout=8)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


def revision(form_html):
    return re.search(r'name="revision" value="([0-9]+)"', form_html).group(1)


def user_id(account_html):
    return int(re.search(r'利用者 ID <code>([0-9]+)</code>', account_html).group(1))


def check_migration(d1, seed):
    # Apply the first four migrations to a separate D1, as for a live upgrade.
    with TemporaryDirectory(prefix="moji-editorial-v4-") as directory:
        old_migrations = Path(directory)
        migrations = PREVIEW.parent / "db/migrations"
        for original in sorted(migrations.glob("*.sql"))[:4]:
            (old_migrations / original.name).write_bytes(original.read_bytes())
        d1("migrations", "apply", "DB", migration_dir=old_migrations)
        d1("execute", "DB", "--file", str(seed), migration_dir=old_migrations)
        d1("execute", "DB", "--command", f"""
            UPDATE proposals SET proposer_key = 'access:{AUTHOR}';
            UPDATE reviews SET reviewer_key = 'access:{REVIEWER}';
            INSERT INTO editorial_roles VALUES
                ('access:{REVIEWER}', 'reviewer'), ('access:{PUBLISHER}', 'publisher');
            INSERT INTO editorial_releases
            SELECT 'preview-before', id, 'access:{PUBLISHER}', '2026-12-12 00:00:00' FROM reviews;
        """, migration_dir=old_migrations)
    d1("migrations", "apply", "DB")
    trace = d1("execute", "DB", "--json", "--command", """
        SELECT author.subject AS author, reviewer.subject AS reviewer, publisher.subject AS publisher,
               reviews.verdict, reviews.assessment, published_at, publication_claims.status AS claim_status
        FROM editorial_releases AS release
        JOIN reviews ON reviews.id = release.review_id
        JOIN proposal_revisions AS rev ON rev.id = reviews.revision_id
        JOIN proposals ON proposals.id = rev.proposal_id
        JOIN publication_claims ON publication_claims.review_id = reviews.id
        JOIN editorial_identities AS author ON author.user_id = proposals.proposer_id
        JOIN editorial_identities AS reviewer ON reviewer.user_id = reviews.reviewer_id
        JOIN editorial_identities AS publisher ON publisher.user_id = release.publisher_id
        JOIN editorial_roles AS review_role ON review_role.user_id = reviewer.user_id AND review_role.role = 'reviewer'
        JOIN editorial_roles AS publish_role ON publish_role.user_id = publisher.user_id AND publish_role.role = 'publisher'
        WHERE author.issuer = 'urn:moji:legacy-actor';
    """)
    assert json.loads(trace)[0]["results"] == [{
        "author": f"access:{AUTHOR}", "reviewer": f"access:{REVIEWER}", "publisher": f"access:{PUBLISHER}",
        "verdict": "approved", "assessment": "independent_review",
        "published_at": "2026-12-12 00:00:00", "claim_status": "included",
    }]
    assert json.loads(d1("execute", "DB", "--json", "--command", "PRAGMA foreign_key_check"))[0]["results"] == []


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("seed", type=Path, help="the local preview-before SQL export")
    parser.add_argument("--legacy-seed", type=Path, help="optional preview-before export from schema v4")
    args = parser.parse_args()
    seed = args.seed.resolve(strict=True)
    subprocess.run(
        ["worker-build", "--release", ".", "--", "--features", "editorial-preview"],
        cwd=PREVIEW, env=ENV, check=True,
    )
    with TemporaryDirectory(prefix="moji-editorial-access-") as directory:
        workdir = Path(directory)
        file = workdir / "wrangler.jsonc"
        persistence = workdir / "d1"
        config = json.loads((PREVIEW / "wrangler.editorial.jsonc").read_text())
        del config["build"]
        config["main"] = str(PREVIEW / config["main"])
        config["d1_databases"][0]["migrations_dir"] = str(PREVIEW.parent / "db/migrations")
        config["vars"] = {"EDITORIAL_ACCESS_AUDIENCE": AUDIENCE}
        file.write_text(json.dumps(config))

        def d1(*args, migration_dir=None, state=persistence):
            settings = json.loads(json.dumps(config))
            if migration_dir is not None:
                settings["d1_databases"][0]["migrations_dir"] = str(migration_dir)
            file.write_text(json.dumps(settings))
            return subprocess.check_output(
                ["wrangler", "d1", *args, "--local", "-c", str(file), "--persist-to", str(state)],
                cwd=PREVIEW, env=ENV, stdin=subprocess.DEVNULL, text=True,
            )

        if args.legacy_seed:
            legacy = workdir / "v4"
            check_migration(lambda *args, **kwargs: d1(*args, **kwargs, state=legacy), args.legacy_seed.resolve())
            with serve(file, config, legacy, REVIEWER) as origin:
                account, _ = http(origin, "/editorial/account", 200)
                assert "権限 提案</p>" in account

        d1("migrations", "apply", "DB")
        d1("execute", "DB", "--file", str(seed))
        count_users = ("execute", "DB", "--json", "--command", "SELECT count(*) AS users FROM editorial_users")
        seed_users = json.loads(d1(*count_users))[0]["results"][0]["users"]

        for identity, audience, service, account in [
            (None, AUDIENCE, False, ACCOUNT),
            (AUTHOR, "wrong-app", False, ACCOUNT),
            (AUTHOR, AUDIENCE, True, ACCOUNT),
            (AUTHOR, AUDIENCE, False, None),
        ]:
            with serve(file, config, persistence, identity, audience, service, account) as origin:
                http(origin, "/editorial/account", 401, headers={"Cf-Access-Jwt-Assertion": "not-a-session"})
                http(origin, "/search", 401)

        with serve(file, config, persistence, REVIEWER) as origin:
            reviewer_id = user_id(http(origin, "/editorial/account", 200)[0])
        with serve(file, config, persistence, PUBLISHER) as origin:
            publisher_id = user_id(http(origin, "/editorial/account", 200)[0])
        assert reviewer_id != publisher_id
        d1("execute", "DB", "--command", f"""
            INSERT INTO editorial_roles VALUES ({reviewer_id}, 'reviewer'), ({publisher_id}, 'publisher');
        """)
        with serve(file, config, persistence, REVIEWER, account=OTHER_ACCOUNT) as origin:
            account, _ = http(origin, "/editorial/account", 200)
            assert user_id(account) != reviewer_id and "権限 提案</p>" in account

        query = "/api/v1/search?" + urlencode({"q": "壹"})
        with serve(file, config, persistence, AUTHOR) as origin:
            with ThreadPoolExecutor(max_workers=4) as pool:
                accounts = list(pool.map(lambda _: http(origin, "/editorial/account", 200), range(4)))
            author_id = user_id(accounts[0][0])
            assert author_id not in {reviewer_id, publisher_id}
            for account, headers in accounts:
                assert user_id(account) == author_id and AUTHOR not in account and "権限 提案</p>" in account
                assert headers["Cache-Control"] == "no-store"
            before = json.loads(http(origin, query, 200)[0])
            assert before["version"] == "preview-before"
            target = next(rel for rel in before["relations"] if rel["kind"] == "legacy_citation")
            fields = {"version": before["version"], "claim": target["claim_id"]}
            page, _ = http(origin, "/editorial/propose?" + urlencode(fields), 200)
            fields["evidence"] = re.search(r'<option value="([0-9]+)">常用漢字表', page).group(1)
            fields["reason"] = "常用漢字表の該当箇所を照合"
            _, submitted = http(origin, "/editorial/propose", 303, fields)
            proposal = submitted["Location"]
            assert "訂正提案の詳細" in http(origin, proposal, 200)[0]

        with serve(file, config, persistence, OTHER_AUTHOR) as origin:
            http(origin, proposal, 404)
            http(origin, proposal + "/review", 404, {"revision": "1"})
            assert proposal not in http(origin, "/editorial/proposals", 200)[0]
            _, distinct = http(origin, "/editorial/propose", 303, fields)
            assert distinct["Location"] != proposal

        d1("execute", "DB", "--command", f"INSERT INTO editorial_roles VALUES ({author_id}, 'reviewer')")
        with serve(file, config, persistence, AUTHOR) as origin:
            assert user_id(http(origin, "/editorial/account", 200)[0]) == author_id
            draft, _ = http(origin, proposal, 200)
            assert 'id="review-reason"' not in draft
            # The reviewer role does not authorize reviewing one's own proposal.
            http(origin, proposal + "/review", 403, {"revision": "1", "verdict": "approved", "reason": "self"})

        with serve(file, config, persistence, REVIEWER) as origin:
            first = revision(http(origin, proposal, 200)[0])
            http(origin, proposal + "/review", 303, {"revision": first, "verdict": "returned", "reason": "原表の記載を追記"})
            http(origin, proposal + "/revise", 403, {"revision": first, **fields})

        with serve(file, config, persistence, AUTHOR) as origin:
            http(origin, proposal + "/revise", 303, {"revision": first, **fields, "reason": "原表は壱（壹）と記載"})

        with serve(file, config, persistence, REVIEWER) as origin:
            draft, _ = http(origin, proposal, 200)
            second = revision(draft)
            assert first != second and "提出履歴" in draft
            http(origin, proposal + "/review", 409, {"revision": first, "verdict": "approved", "reason": "old draft"})

        with serve(file, config, persistence, PUBLISHER) as origin:
            current, _ = http(origin, proposal, 200)
            assert "新しい版として公開" not in current
            http(origin, proposal + "/publish", 400, {"revision": second})

        with serve(file, config, persistence, REVIEWER) as origin:
            http(origin, proposal + "/review", 303, {"revision": second, "verdict": "approved", "reason": "原表を確認"})
            http(origin, proposal + "/publish", 403, {"revision": second})
            assert json.loads(http(origin, query, 200)[0]) == before

        with serve(file, config, persistence, PUBLISHER) as origin:
            http(origin, proposal + "/review", 403, {"revision": second})
            http(origin, proposal + "/publish", 303, {"revision": second})
            released, _ = http(origin, proposal, 200)
            assert f"公開者 <code>{publisher_id}</code>" in released
            actual = json.loads(http(origin, query, 200)[0])
            assert actual["version"] == f"editorial-{second}"
            assert actual["relations"] == [rel for rel in before["relations"] if rel != target]
            assert actual["cluster"] == before["cluster"]
            assert json.loads(http(origin, query + "&version=preview-before", 200)[0]) == before

        trace = json.loads(d1("execute", "DB", "--json", "--command", """
            SELECT proposer_id, reviewer_id, publisher_id, assessment
            FROM editorial_releases
            JOIN reviews ON reviews.id = editorial_releases.review_id
            JOIN proposal_revisions ON proposal_revisions.id = reviews.revision_id
            JOIN proposals ON proposals.id = proposal_revisions.proposal_id;
        """))
        assert trace[0]["results"] == [{
            "proposer_id": author_id, "reviewer_id": reviewer_id, "publisher_id": publisher_id,
            "assessment": "independent_review",
        }]
        solo_config = {**config, "vars": {**config["vars"], "EDITORIAL_SOLO_PUBLICATION": "1"}}
        with serve(file, solo_config, persistence, AUTHOR) as origin:
            target = next(rel for rel in actual["relations"] if rel["kind"] == "specialized_semantic_variant")
            fields = {"version": actual["version"], "claim": target["claim_id"]}
            page, _ = http(origin, "/editorial/propose?" + urlencode(fields), 200)
            fields["evidence"] = re.search(r'<option value="([0-9]+)">常用漢字表', page).group(1)
            _, submitted = http(origin, "/editorial/propose", 303, {**fields, "reason": "単独確認用の提案"})
            solo = submitted["Location"]
            draft, _ = http(origin, solo, 200)
            assert "単独確認で公開" not in draft
            confirm = {"revision": "0", "reason": "試行版の資料と差分を確認"}
            http(origin, solo + "/publish-solo", 403, confirm)

        d1("execute", "DB", "--command", f"INSERT INTO editorial_roles VALUES ({author_id}, 'publisher')")
        with serve(file, config, persistence, AUTHOR) as origin:
            assert "単独確認で公開" not in http(origin, solo, 200)[0]
            http(origin, solo + "/publish-solo", 404, confirm)

        with serve(file, solo_config, persistence, PUBLISHER) as origin:
            assert "単独確認で公開" not in http(origin, solo, 200)[0]
            http(origin, solo + "/publish-solo", 403, confirm)

        with serve(file, solo_config, persistence, AUTHOR) as origin:
            draft, _ = http(origin, solo, 200)
            assert "単独確認で公開" in draft
            confirm["revision"] = revision(draft)
            http(origin, solo + "/publish-solo", 400, {**confirm, "reason": " "})
            http(origin, solo + "/publish-solo", 409, {**confirm, "revision": first})
            http(origin, solo + "/review", 403, {**confirm, "verdict": "approved"})
            http(origin, solo + "/publish", 400, confirm)
            assert json.loads(http(origin, query, 200)[0]) == actual
            http(origin, solo + "/publish-solo", 303, confirm)
            http(origin, solo + "/publish-solo", 303, {**confirm, "reason": "再送で履歴は更新しない"})
            released, _ = http(origin, solo, 200)
            assert "公開済み（第三者未審査）" in released
            assert f"確認者 <code>{author_id}</code>" in released
            assert confirm["reason"] in released
            result = json.loads(http(origin, query, 200)[0])
            assert result["version"] == f"editorial-{confirm['revision']}"
            assert result["relations"] == [rel for rel in actual["relations"] if rel != target]
            assert result["cluster"] == actual["cluster"]
            assert "第三者未審査" in http(origin, "/search", 200)[0]

        history = json.loads(d1("execute", "DB", "--json", "--command", """
            SELECT proposer_id, reviewer_id, publisher_id, assessment, review.reason,
                   evidence.record_id AS evidence, claim.status
            FROM editorial_releases AS release
            JOIN reviews AS review ON review.id = release.review_id
            JOIN proposal_revisions AS rev ON rev.id = review.revision_id
            JOIN proposals ON proposals.id = rev.proposal_id
            JOIN review_evidence AS evidence ON evidence.review_id = review.id
            JOIN publication_claims AS claim ON claim.review_id = review.id AND claim.publication_key = release.publication_key
            WHERE review.assessment = 'solo_confirmation';
        """))
        assert history[0]["results"] == [{
            "proposer_id": author_id, "reviewer_id": author_id, "publisher_id": author_id,
            "assessment": "solo_confirmation", "reason": confirm["reason"],
            "evidence": int(fields["evidence"]), "status": "excluded",
        }]
        assert json.loads(d1(*count_users))[0]["results"] == [{"users": seed_users + 5}]
    print("Local Access boundary, proposal ownership, independent review, solo confirmation, and publication audit verified.")


if __name__ == "__main__":
    main()
