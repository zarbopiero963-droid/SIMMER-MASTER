// Offline comparison only: invoke the installed native handlers with a fail-closed fetch stub.
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { join, resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { test } from "node:test";

const root = resolve(process.argv[2] ?? "node_modules/simmer-mcp");
const pkg = JSON.parse(await readFile(join(root, "package.json"), "utf8"));
assert.equal(pkg.name, "simmer-mcp");
assert.equal(pkg.version, "3.5.13");

function fixture(t, { reject = false, readsUnavailable = false, tradeReply, tradeError } = {}) {
    const calls = [];
    const origin = "https://simmer-fixture.invalid";
    t.mock.method(globalThis, "fetch", async (url, init) => {
        const { origin: actual, pathname } = new URL(url);
        assert.equal(actual, origin);
        const method = init.method ?? "GET";
        const body = init.body ? JSON.parse(init.body) : undefined;
        calls.push({ method, pathname, body });
        switch (method + " " + pathname) {
            case "GET /api/sdk/agents/me":
                return Response.json({ trading_paused: true, real_trading_enabled: false },
                    { status: readsUnavailable ? 503 : 200 });
            case "GET /api/sdk/briefing":
                return Response.json({ risk_alerts: [] }, { status: readsUnavailable ? 503 : 200 });
            case "GET /api/sdk/positions":
                return Response.json({ positions: [] }, { status: readsUnavailable ? 503 : 200 });
            case "POST /api/sdk/trade":
                if (tradeError) throw tradeError;
                if (tradeReply !== undefined) return Response.json(tradeReply);
                return reject ? Response.json({ detail: "fixture denial" }, { status: 403 })
                    : Response.json({ success: true, trade_id: "fixture-only" });
            default:
                assert.fail("Unexpected method/path: " + method + " " + pathname);
        }
    });
    return { calls, origin };
}

const dist = name => import(pathToFileURL(join(root, "dist", name)).href);
const ctx = { allowLive: false, skipPreflight: false };
const buy = { market_id: "fixture", side: "yes", action: "buy", amount: 1.25, venue: "sim", dry_run: false };

test("official SIM preflight does not back its verdict with a settings read", async t => {
    const { calls, origin } = fixture(t);
    const { SimmerApi } = await dist("api.js");
    const { evaluateSdkPreflight } = await dist("preflight-gate.js");
    const result = await evaluateSdkPreflight(new SimmerApi("fixture", origin, pkg.version),
        { venue: "sim", plannedAmount: 1.25, exposureCapUsd: 0 });
    assert.deepEqual(result, { ok_to_trade: true, blockers: [] });
    assert.deepEqual(calls.map(c => c.method + " " + c.pathname).sort(), [
        "GET /api/sdk/agents/me", "GET /api/sdk/briefing", "GET /api/sdk/positions",
    ]);
});

test("official SIM preflight does not treat unavailable reads as a SIM authorization failure", async t => {
    const { calls, origin } = fixture(t, { readsUnavailable: true });
    const { SimmerApi } = await dist("api.js");
    const { evaluateSdkPreflight } = await dist("preflight-gate.js");
    assert.equal((await evaluateSdkPreflight(new SimmerApi("fixture", origin, pkg.version),
        { venue: "sim", plannedAmount: 1.25, exposureCapUsd: 0 })).ok_to_trade, true);
    assert.equal(calls.length, 3);
    assert.ok(calls.every(c => c.method === "GET"));
});

for (const input of [buy, { market_id: "fixture", side: "no", action: "sell",
    shares: 0.125, venue: "sim", dry_run: false }]) {
    test("native " + input.action + " fixture: route and missing upstream idempotency field", async t => {
        const { calls, origin } = fixture(t);
        const { SimmerApi } = await dist("api.js");
        const { executeTrade } = await dist("trade-primitives.js");
        const result = await executeTrade(new SimmerApi("fixture", origin, pkg.version),
            { ...input, idempotency_key: "fixture-key" }, ctx);
        assert.notEqual(result.isError, true);
        assert.deepEqual(calls.filter(c => c.method === "POST"),
            [{ method: "POST", pathname: "/api/sdk/trade", body: input }]);
        assert.equal(calls.length, 4);
    });
}

test("native LIVE input with LIVE disabled is coerced into a SIM preview", async t => {
    const { calls, origin } = fixture(t);
    const { SimmerApi } = await dist("api.js");
    const { executeTrade } = await dist("trade-primitives.js");
    await executeTrade(new SimmerApi("fixture", origin, pkg.version), { ...buy, venue: "polymarket" }, ctx);
    assert.deepEqual(calls, [{ method: "POST", pathname: "/api/sdk/trade",
        body: { ...buy, dry_run: true } }]);
});

test("a provider denial remains a denial even after positive native preflight", async t => {
    const { calls, origin } = fixture(t, { reject: true });
    const { SimmerApi } = await dist("api.js");
    const { executeTrade } = await dist("trade-primitives.js");
    const result = await executeTrade(new SimmerApi("fixture", origin, pkg.version), buy, ctx);
    assert.equal(result.isError, true);
    assert.equal(calls.filter(c => c.method === "POST").length, 1);
});


// HTTP acceptance, a fill, and a provably final local journal decision are
// distinct. Only the first two are represented by this native response.
test("native SIM MCP preserves pending status without looking up a fill", async t => {
    const reply = { success: true, trade_id: "fixture-pending", fill_status: "submitted",
        shares_filled: 0, cost: 0 };
    const { calls, origin } = fixture(t, { tradeReply: reply });
    const { SimmerApi } = await dist("api.js");
    const { executeTrade } = await dist("trade-primitives.js");
    const result = await executeTrade(new SimmerApi("fixture", origin, pkg.version), buy, ctx);
    assert.notEqual(result.isError, true);
    assert.deepEqual(JSON.parse(result.content[0].text.replace(/^Trade result:\s*/, "")), reply);
    assert.equal(calls.length, 4);
    assert.equal(calls.filter(c => c.method === "POST").length, 1);
    assert.deepEqual(calls.at(-1), { method: "POST", pathname: "/api/sdk/trade", body: buy });
});

test("native SIM MCP does not resend a trade when transport returns no response", async t => {
    const { calls, origin } = fixture(t, { tradeError: new TypeError("fixture response lost") });
    const { SimmerApi } = await dist("api.js");
    const { executeTrade } = await dist("trade-primitives.js");
    const result = await executeTrade(new SimmerApi("fixture", origin, pkg.version), buy, ctx);
    assert.equal(result.isError, true);
    assert.doesNotMatch(JSON.stringify(result), /trade_id|fill_status/);
    assert.equal(calls.length, 4);
    assert.equal(calls.filter(c => c.method === "POST").length, 1);
    assert.deepEqual(calls.at(-1), { method: "POST", pathname: "/api/sdk/trade", body: buy });
});

for (const reportedScope of [
    { market_id: "fixture-cashout", venue: "sim" },
    { market_id: "fixture-unrelated", venue: "polymarket" },
]) {
    test("native cashout partial receipt is not scope-attested: " + reportedScope.venue, async t => {
        const input = { market_id: "fixture-cashout", side: "no", action: "sell",
            shares: 0.125, venue: "sim", dry_run: false };
        const reply = { success: true, trade_id: "fixture-partial-cashout",
            ...reportedScope, side: "no", action: "sell", fill_status: "partial",
            shares_sold: "0.075", proceeds: "0.042", fee: "0.001" };
        const { calls, origin } = fixture(t, { tradeReply: reply });
        const { SimmerApi } = await dist("api.js");
        const { executeTrade } = await dist("trade-primitives.js");
        const result = await executeTrade(new SimmerApi("fixture", origin, pkg.version), input, ctx);
        assert.notEqual(result.isError, true);
        // The native handler preserves even a receipt with conflicting scope;
        // it does not certify the position, fill, net balance, or ownership.
        assert.deepEqual(JSON.parse(result.content[0].text.replace(/^Trade result:\s*/, "")), reply);
        assert.deepEqual(calls.filter(c => c.method === "POST"),
            [{ method: "POST", pathname: "/api/sdk/trade", body: input }]);
        assert.equal(calls.at(-1).method, "POST");
        assert.deepEqual(calls.slice(0, -1).map(c => c.method + " " + c.pathname).sort(), [
            "GET /api/sdk/agents/me", "GET /api/sdk/briefing", "GET /api/sdk/positions",
        ]);
    });
}
