// Discovery only: compare authentic-profile names to the versioned project matrix.
import assert from "node:assert/strict";
import { readFile, writeFile, mkdtemp, rm } from "node:fs/promises";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(process.argv[2] ?? "node_modules/simmer-mcp");
const pkg = JSON.parse(await readFile(join(root, "package.json"), "utf8"));
const matrix = JSON.parse(await readFile(join(here, "../docs/SIMMER_OFFICIAL_MCP_3_5_13.json"), "utf8"));
assert.equal(pkg.name, "simmer-mcp");
assert.equal(pkg.version, matrix.version);
assert.equal(matrix.tools.length, 24);
const require = createRequire(join(root, "package.json"));
const load = name => import(pathToFileURL(require.resolve(name)).href);
const { Client } = await load("@modelcontextprotocol/sdk/client/index.js");
const { StdioClientTransport } = await load("@modelcontextprotocol/sdk/client/stdio.js");
const home = await mkdtemp(join(tmpdir(), "simmer-discovery-"));
const preload = join(home, "offline.cjs");
await writeFile(preload, `
  const deny = () => { throw new Error("offline discovery: I/O denied"); };
  globalThis.fetch = deny;
  require("node:net").Socket.prototype.connect = deny;
  require("node:dgram").createSocket = deny;
  const cp = require("node:child_process");
  for (const k of ["spawn", "spawnSync", "exec", "execFile", "execSync", "execFileSync", "fork"]) cp[k] = deny;
  require("node:module").syncBuiltinESMExports();
`);
async function list(key) {
    const transport = new StdioClientTransport({
        command: process.execPath, args: ["--require", preload, join(root, "dist/mcp-server.js")],
        cwd: home, env: { HOME: home, USERPROFILE: home, XDG_CONFIG_HOME: home,
            SIMMER_API_KEY: key, SIMMER_MCP_ALLOW_LIVE: "false",
            SIMMER_API_URL: "https://simmer-discovery.invalid" }, stderr: "pipe",
    });
    transport.stderr?.resume();
    const client = new Client({name:"simmer-matrix-offline", version:"1.0.0"});
    try {
        await client.connect(transport, { timeout: 10000 });
        assert.equal(client.getServerVersion()?.version, matrix.version);
        const tools = [], cursors = new Set();
        let cursor;
        do {
            assert(!cursors.has(cursor), "duplicate discovery cursor");
            cursors.add(cursor);
            const page = await client.listTools(cursor ? {cursor} : undefined, {timeout: 10000});
            tools.push(...page.tools);
            cursor = page.nextCursor;
            assert(tools.length <= 24, "unexpected tool count");
        } while (cursor);
        return tools;
    } finally { await client.close(); }
}
try {
    const auth = await list("fixture-not-a-credential");
    const publicTools = await list("");
    const byName = new Map(auth.map(x => [x.name, x]));
    const expected = new Set(matrix.tools.map(x => x.tool));
    assert.deepEqual(new Set(byName.keys()), expected);
    assert.equal(auth.length, expected.size);
    assert.deepEqual(new Set(publicTools.map(x => x.name)),
        new Set(matrix.tools.filter(t => t.keyless).map(t => t.tool)));
    assert.equal(publicTools.length, 10);
    for (const row of matrix.tools) {
        const tool = byName.get(row.tool);
        assert.equal(tool.annotations?.readOnlyHint, row.readOnlyHint, row.tool);
        assert(tool.inputSchema?.type === "object", row.tool);
        assert(!tool.outputSchema, row.tool + " unexpected contract drift");
    }
    const trade = byName.get("simmer_trade").inputSchema.properties;
    assert.equal(trade.venue.default, "sim");
    assert.equal(trade.dry_run.default, true);
    assert(!Object.hasOwn(trade, "idempotency_key"));
    assert.deepEqual(Object.keys(byName.get("get_portfolio").inputSchema.properties ?? {}), []);
    assert.deepEqual(Object.keys(byName.get("get_positions").inputSchema.properties ?? {}), ["venue"]);
    assert.deepEqual(Object.keys(byName.get("get_expiring_positions").inputSchema.properties ?? {}), ["hours"]);
    console.log("24 tools (fixture key), 10 keyless; 24 input-schema shapes and annotations; discovery only, no tool calls.");
} finally { await rm(home, {recursive:true, force:true}); }
