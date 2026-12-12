#!/usr/bin/env python3
"""Exercise the role boundaries through Wrangler's local Access context."""

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import socket
import subprocess
from tempfile import TemporaryDirectory
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener


PREVIEW = Path(__file__).resolve().parents[1] / "preview"
AUDIENCE = "moji-editorial-test"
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
def serve(config_file, config, persistence, identity=None, audience=AUDIENCE, service=False):
    settings = dict(config)
    if identity is not None:
        settings["access"] = {"dev": {"aud": audience, "identity": {
            "user_uuid": identity, "service_token_status": service,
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
                    with OPENER.open(origin + "/search/style.css", timeout=1):
                        break
                except HTTPError as error:
                    error.close()
                    break
                except (URLError, OSError):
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("seed", type=Path, help="the local preview-before SQL export")
    seed = parser.parse_args().seed.resolve(strict=True)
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

        def d1(*args):
            return subprocess.check_output(
                ["wrangler", "d1", *args, "--local", "-c", str(file), "--persist-to", str(persistence)],
                cwd=PREVIEW, env=ENV, stdin=subprocess.DEVNULL, text=True,
            )

        d1("migrations", "apply", "DB")
        d1("execute", "DB", "--file", str(seed))
        d1("execute", "DB", "--command", f"""
            INSERT INTO editorial_roles VALUES
                ('access:{REVIEWER}', 'reviewer'), ('access:{PUBLISHER}', 'publisher');
        """)

        for identity, audience, service in [(None, AUDIENCE, False),
                                            (AUTHOR, "wrong-app", False),
                                            (AUTHOR, AUDIENCE, True)]:
            with serve(file, config, persistence, identity, audience, service) as origin:
                http(origin, "/editorial/account", 401, headers={"Cf-Access-Jwt-Assertion": "not-a-session"})
                http(origin, "/search", 401)

        query = "/api/v1/search?" + urlencode({"q": "壹"})
        with serve(file, config, persistence, AUTHOR) as origin:
            account, headers = http(origin, "/editorial/account", 200)
            assert AUTHOR in account and "権限 提案</p>" in account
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

        d1("execute", "DB", "--command", f"INSERT INTO editorial_roles VALUES ('access:{AUTHOR}', 'reviewer')")
        with serve(file, config, persistence, AUTHOR) as origin:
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
            assert f"access:{PUBLISHER}" in released
            actual = json.loads(http(origin, query, 200)[0])
            assert actual["version"] == f"editorial-{second}"
            assert actual["relations"] == [rel for rel in before["relations"] if rel != target]
            assert actual["cluster"] == before["cluster"]
            assert json.loads(http(origin, query + "&version=preview-before", 200)[0]) == before

        trace = json.loads(d1("execute", "DB", "--json", "--command", """
            SELECT proposer_key, reviewer_key, publisher_key
            FROM editorial_releases
            JOIN reviews ON reviews.id = editorial_releases.review_id
            JOIN proposal_revisions ON proposal_revisions.id = reviews.revision_id
            JOIN proposals ON proposals.id = proposal_revisions.proposal_id;
        """))
        assert trace[0]["results"] == [{
            "proposer_key": f"access:{AUTHOR}", "reviewer_key": f"access:{REVIEWER}",
            "publisher_key": f"access:{PUBLISHER}",
        }]
    print("Local Access boundary, proposal ownership, independent review, and publication audit verified.")


if __name__ == "__main__":
    main()
