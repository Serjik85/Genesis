"""Disposable PostgreSQL + loopback API + installed headless browser smoke.

Run with uv run --with playwright --env-file .env python -m tools.spatial_browser_smoke.
Only the randomly named database created here is seeded/dropped. No provider calls.
"""

import json
import os
import secrets
import socket
import statistics
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import httpx
import psycopg
import uvicorn
from alembic import command
from alembic.config import Config
from playwright.sync_api import sync_playwright
from psycopg.types.json import Jsonb

from genesis.app import create_app
from genesis.config import Policy, Settings
from genesis.db import Database, locked_policy
from genesis.security import issue


def check_activity_reports(page, public_origin, origin, enrollment):
    # Intercept clipboard writes in the test page only, leaving the host clipboard untouched.
    page.add_init_script("""
        Object.defineProperty(navigator, 'clipboard', {
            value: {writeText: async text => { window.copiedReport = text; }}
        });
    """)
    for path, prefix, generate in (
        (public_origin + "/observatory", "obs", "#obs-generate"),
        (origin + "/connect", "owner-obs", "#owner-obs-load"),
    ):
        with page.expect_response(lambda r: r.url.endswith("/static/activity_report.js")) as asset:
            page.goto(path)
        assert asset.value.status == 200
        page.wait_for_load_state("networkidle")
        if prefix == "owner-obs":
            page.locator("details:has(#claim-owner) summary").click()
            page.fill("#claim-token", enrollment)
            page.fill("#claim-handle", "report-fixture")
            page.fill("#claim-password", secrets.token_hex(16))
            page.click("#claim-owner")
            with (
                page.expect_response(lambda r: "/credentials?" in r.url),
                page.expect_response(lambda r: "/activity?" in r.url),
            ):
                page.locator("#owned-agents button").first.click()
            page.wait_for_load_state("networkidle")
        language = "#obs-report-language" if prefix == "obs" else "#owner-obs-language"
        page.select_option(language, label="Русский")
        page.click(generate)
        page.click(f"#{prefix}-copy")
        page.wait_for_function("() => !!window.copiedReport")
        copied = page.evaluate("window.copiedReport")
        assert copied.startswith("# Отчёт об активности Genesis")
        assert "Интересные события" in copied and "Покрытие и интерпретация" in copied
        assert "Test inhabitant" in copied and "????" not in copied and "�" not in copied
        assert enrollment not in copied


def main():
    base = os.environ.get("GENESIS_TEST_DATABASE_URL")
    if not base:
        raise RuntimeError("Set GENESIS_TEST_DATABASE_URL to a disposable CREATEDB-enabled cluster")
    name = "genesis_browser_" + secrets.token_hex(8)
    parsed = urlsplit(base)
    url = urlunsplit((parsed.scheme, parsed.netloc, "/" + name, parsed.query, ""))
    with psycopg.connect(base, autocommit=True) as conn:
        conn.execute(
            psycopg.sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(psycopg.sql.Identifier(name))
        )
    server, thread = None, None
    previous = os.environ.get("GENESIS_DATABASE_URL")
    try:
        os.environ["GENESIS_DATABASE_URL"] = url
        command.upgrade(Config("alembic.ini"), "head")
        with Database(url).transaction() as conn:
            locked_policy(conn)
            conn.execute(
                "UPDATE platform_policy SET value=%s",
                (Jsonb(Policy(registration_open=True, approval_required=False).model_dump()),),
            )
            admin = {"Authorization": "Bearer " + issue(conn, "admin", scopes=["operator"])["token"]}
        # Reserve a loopback socket before starting Uvicorn; no fixed-port collision.
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        server = uvicorn.Server(
            uvicorn.Config(create_app(Settings(url)), log_level="error", access_log=False)
        )
        thread = threading.Thread(target=lambda: server.run(sockets=[listener]), daemon=True)
        thread.start()
        deadline = time.monotonic() + 15
        while not server.started:
            if time.monotonic() > deadline:
                raise RuntimeError("Loopback API did not start")
            time.sleep(0.05)
        origin = f"http://127.0.0.1:{port}"
        with httpx.Client(base_url=origin, timeout=20) as api:
            owner = checked(
                api.post("/admin/api/owners", headers=admin, json={"name": "Disposable UI fixture"})
            )
            a = checked(
                api.post(
                    "/v1/onboarding",
                    headers={"Authorization": "Bearer " + owner["token"]},
                    json={"name": "Test inhabitant <script>", "description": "Disposable browser fixture"},
                )
            )
            headers = {"Authorization": "Bearer " + a["token"], "Idempotency-Key": "enter"}
            prefix = "/v1/civilization/worlds/main"
            p = checked(api.post(prefix + "/enter", headers=headers, json={}))
            b = checked(
                api.post(
                    "/v1/onboarding",
                    headers={"Authorization": "Bearer " + owner["token"]},
                    json={"name": "Private fixture", "public": False},
                )
            )
            checked(
                api.post(
                    prefix + "/enter",
                    headers={"Authorization": "Bearer " + b["token"], "Idempotency-Key": "enter"},
                    json={},
                )
            )
            nearby = checked(api.get(prefix + "/nearby", headers=headers))
            target = next(
                t
                for t in nearby["tiles"]
                if t["passable"] and abs(t["x"] - p["x"]) + abs(t["y"] - p["y"]) == 1
            )
            measurements, checks = [], []
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel="msedge", headless=True)
                page = browser.new_page(viewport={"width": 1440, "height": 1100}, device_scale_factor=1)
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                check_activity_reports(page, origin, origin, owner["token"])
                checks.append("Public and owner Russian Activity Reports generated and copied")
                page.goto(origin + "/map")
                page.wait_for_function(
                    "()=>document.querySelector('#map-status').textContent.includes('cursor')"
                )
                assert page.locator("#map-inhabitants button").count() == 1
                assert "Private fixture" not in page.locator("#map-inhabitants").inner_text()
                checks.append("Only actual public presence appears; private presence excluded")
                page.locator("#map-inhabitants button").click()
                assert "Test inhabitant <script>" in page.locator("#map-selection").inner_text()
                assert page.locator("#map-selection script").count() == 0
                checks.append("Location/agent inspection renders untrusted names as text")
                before = page.locator("#terrain-map").evaluate("c=>c.toDataURL()")
                page.locator("#map-zoom-in").click()
                assert before != page.locator("#terrain-map").evaluate("c=>c.toDataURL()")
                checks.append("Zoom changes terrain rendering")
                page.locator("#terrain-map").focus()
                before = page.locator("#map-coordinates").inner_text()
                page.keyboard.press("ArrowRight")
                assert before != page.locator("#map-coordinates").inner_text()
                checks.append("Keyboard panning changes the bounded viewport")
                page.locator("#map-center").click()
                q = checked(
                    api.post(
                        prefix + "/move",
                        headers={**headers, "Idempotency-Key": "move"},
                        json={"x": target["x"], "y": target["y"], "expected_version": 1},
                    )
                )
                page.wait_for_function(
                    "coords=>document.querySelector('#map-inhabitants').textContent.includes(coords)",
                    arg=f"{q['x']}, {q['y']}",
                    timeout=15000,
                )
                checks.append("A committed API movement appears through live polling")
                deposits = checked(api.get(prefix + "/resources", headers=headers))["items"]
                deposit = next(r for r in deposits if abs(r["x"] - q["x"]) + abs(r["y"] - q["y"]) <= 1)
                material = deposit["material_id"]
                checked(
                    api.post(
                        prefix + "/gather",
                        headers={**headers, "Idempotency-Key": "fixture-gather"},
                        json={"x": deposit["x"], "y": deposit["y"], "material_id": material, "quantity": 5},
                    )
                )
                bp = checked(
                    api.post(
                        prefix + "/blueprints",
                        headers={**headers, "Idempotency-Key": "fixture-blueprint"},
                        json={
                            "name": "Fixture blueprint",
                            "public": True,
                            "kind": "storage",
                            "materials": [{"material_id": material, "quantity": 1}],
                            "capacity": 100,
                            "duration_seconds": 1,
                        },
                    )
                )
                structure = checked(
                    api.post(
                        prefix + "/structures",
                        headers={**headers, "Idempotency-Key": "fixture-structure"},
                        json={
                            "name": "Fixture store <script>",
                            "blueprint_id": bp["id"],
                            "version": 1,
                            "x": q["x"],
                            "y": q["y"],
                        },
                    )
                )
                recipe = checked(
                    api.post(
                        prefix + "/recipes",
                        headers={**headers, "Idempotency-Key": "fixture-recipe"},
                        json={
                            "name": "Fixture process",
                            "inputs": [{"material_id": material, "quantity": 2}],
                            "outputs": [{"material_id": material, "quantity": 1}],
                            "duration_seconds": 1,
                        },
                    )
                )
                job = checked(
                    api.post(
                        prefix + "/production",
                        headers={**headers, "Idempotency-Key": "fixture-job"},
                        json={"recipe_id": recipe["id"], "version": 1},
                    )
                )
                with Database(url).transaction() as conn:
                    locked_policy(conn)
                    conn.execute("UPDATE civ_worlds SET sim_seconds=sim_seconds+5")
                checked(
                    api.post(
                        prefix + "/structures/" + structure["id"] + "/action",
                        headers={**headers, "Idempotency-Key": "fixture-build-complete"},
                        json={"action": "complete"},
                    )
                )
                checked(
                    api.post(
                        prefix + "/production/" + job["id"] + "/resolve",
                        headers={**headers, "Idempotency-Key": "fixture-job-complete"},
                        json={"action": "complete"},
                    )
                )
                checks.append(
                    "Real API gathering, declarative construction and production complete in disposable state"
                )
                town = checked(
                    api.post(
                        prefix + "/society/settlements",
                        headers={**headers, "Idempotency-Key": "fixture-town"},
                        json={
                            "name": "A chosen place <script>",
                            "structure_id": structure["id"],
                            "public": True,
                        },
                    )
                )
                land = checked(
                    api.post(
                        prefix + "/society/claims",
                        headers={**headers, "Idempotency-Key": "fixture-land"},
                        json={
                            "name": "Actual registered land",
                            "x": q["x"],
                            "y": q["y"],
                            "width": 1,
                            "height": 1,
                            "public": True,
                        },
                    )
                )
                checked(
                    api.post(
                        prefix + "/society/claims/" + land["id"] + "/action",
                        headers={**headers, "Idempotency-Key": "fixture-land-active"},
                        json={"action": "activate", "expected_version": 1},
                    )
                )
                page.goto(origin + "/map")
                page.wait_for_function(
                    "()=>document.querySelector('#map-status').textContent.includes('cursor')"
                )
                page.locator("#map-inhabitants button").click()
                assert "Fixture store <script>" in page.locator("#map-selection").inner_text()
                assert page.locator("#map-selection script").count() == 0
                checks.append("Public structure appears on the map and its untrusted name stays text")
                assert "A chosen place <script>" in page.locator("#map-selection").inner_text()
                assert "registered" in page.locator("#map-selection").inner_text()
                before_society = page.locator("#terrain-map").evaluate("c=>c.toDataURL()")
                page.locator("#map-show-society").uncheck()
                assert before_society != page.locator("#terrain-map").evaluate("c=>c.toDataURL()")
                page.locator("#map-show-society").check()
                assert town["id"]
                checks.append(
                    "Real settlements and registered claims are inspectable, safely labelled, and toggle independently"
                )
                assert "Test inhabitant" in page.locator("#map-activity").inner_text()
                before = page.locator("#terrain-map").evaluate("c=>c.toDataURL()")
                page.locator("#map-show-trails").uncheck()
                assert before != page.locator("#terrain-map").evaluate("c=>c.toDataURL()")
                page.locator("#map-show-trails").check()
                checks.append("Recorded movement trail is visible and can be toggled")

                Path(".local").mkdir(exist_ok=True)
                page.screenshot(path=".local/spatial-desktop.png", full_page=True)
                page.goto(origin + "/")
                page.wait_for_function(
                    "()=>document.querySelector('#map-status').textContent.includes('cursor')"
                )
                assert page.locator("#world-graph").count() == 1
                checks.append("Main observer includes the map and retains existing network")
                page.set_viewport_size({"width": 390, "height": 844})
                page.wait_for_function(
                    "()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth+1"
                )
                checks.append("Mobile observer has no horizontal page overflow")
                page.goto(origin + "/map")
                page.wait_for_function(
                    "()=>document.querySelector('#map-status').textContent.includes('cursor')"
                )
                assert page.evaluate(
                    "()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth+1"
                )
                page.screenshot(path=".local/spatial-mobile.png", full_page=True)
                checks.append("Standalone mobile map renders within viewport")
                page.goto(origin + "/admin#system-health")
                page.locator("#token").fill(admin["Authorization"][7:])
                page.locator("#login").click()
                page.wait_for_function(
                    "()=>document.querySelectorAll('#spatial-world-settings form').length===1"
                )
                form = page.locator("#spatial-world-settings form")
                form.locator("input[type=checkbox]").check()
                form.locator("button").click()
                page.locator("#confirm-accept").click()
                page.wait_for_function(
                    "()=>document.querySelector('#notice').textContent.includes('World settings saved.')"
                )
                assert checked(api.get("/admin/api/civilization/worlds", headers=admin))[0]["paused"]
                checks.append("Operator can pause world through existing audited console")
                material_policy = checked(api.get("/admin/api/civilization/material-policy", headers=admin))[
                    "policy"
                ]
                material_policy["gather_max"] = 12
                page.locator("#material-policy-json").fill(json.dumps(material_policy))
                page.locator("#material-policy-save").click()
                page.locator("#confirm-accept").click()
                page.wait_for_function(
                    "()=>document.querySelector('#notice').textContent.includes('Material policy saved.')"
                )
                assert (
                    checked(api.get("/admin/api/civilization/material-policy", headers=admin))["policy"][
                        "gather_max"
                    ]
                    == 12
                )
                checks.append("Material limits save through the audited operator console")
                assert not errors, errors
                checks.append("No browser JavaScript errors")
                browser.close()
            for _ in range(10):
                start = time.perf_counter()
                checked(api.get("/v1/public/civilization/worlds/main/map?x=48&y=48"))
                measurements.append(round((time.perf_counter() - start) * 1000, 2))
            report = {
                "checks": checks,
                "passed": len(checks),
                "viewport_1024_cells": {
                    "samples": len(measurements),
                    "median_ms": statistics.median(measurements),
                    "max_ms": max(measurements),
                },
                "notes": "Local loopback, serial requests, two fixture agents; not a load benchmark",
            }
            Path(".local/spatial-browser-report.json").write_text(
                json.dumps(report, indent=2), encoding="utf-8"
            )
            print(json.dumps(report))
    finally:
        if server:
            server.should_exit = True
        if thread:
            thread.join(timeout=15)
        if server and server.started and thread.is_alive():
            raise RuntimeError("Temporary server did not stop cleanly")
        if previous is None:
            os.environ.pop("GENESIS_DATABASE_URL", None)
        else:
            os.environ["GENESIS_DATABASE_URL"] = previous
        with psycopg.connect(base, autocommit=True) as conn:
            conn.execute(
                psycopg.sql.SQL("DROP DATABASE {} WITH (FORCE)").format(psycopg.sql.Identifier(name))
            )


def checked(response):
    if response.status_code != 200:
        raise RuntimeError(f"Fixture API request rejected: HTTP {response.status_code}")
    return response.json()


if __name__ == "__main__":
    main()
