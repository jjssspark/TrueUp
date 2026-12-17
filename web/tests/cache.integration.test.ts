import { type ChildProcess, spawn } from "node:child_process";
import { readdirSync, readFileSync } from "node:fs";
import { createServer } from "node:http";
import type { AddressInfo } from "node:net";
import { join } from "node:path";
import { afterAll, beforeAll, beforeEach, expect, test } from "vitest";
import { makeStatus } from "./fixtures";

const TOKEN = "integration-token-".padEnd(40, "w");
const NEXT = join("node_modules", "next", "dist", "bin", "next");
const WEB_PORT = 3987;
const WEB = `http://127.0.0.1:${WEB_PORT}`;

type Mode = "ok" | "error" | "dead";
const api = { mode: "ok" as Mode, calls: 0, checkedAt: "2026-12-17T01:11:11Z" };

const server = createServer((request, response) => {
  api.calls += 1;
  if (api.mode === "dead") return void request.socket.destroy();
  const isAllowed = request.headers.authorization === `Bearer ${TOKEN}`;
  response.statusCode = api.mode === "error" ? 500 : isAllowed ? 200 : 401;
  response.setHeader("Content-Type", "application/json");
  const success = response.statusCode === 200;
  const data = success ? makeStatus({ lastCheckedAt: api.checkedAt }) : null;
  response.end(JSON.stringify({ success, data, error: null }));
});
let web: ChildProcess;

beforeAll(async () => {
  await new Promise<void>((done) => server.listen(0, "127.0.0.1", done));
  const { port } = server.address() as AddressInfo;
  const env = {
    ...process.env,
    NODE_ENV: "production" as const,
    TRUEUP_API_URL: `http://127.0.0.1:${port}`,
    WEB_TOKEN: TOKEN,
  };
  await run([NEXT, "build"], env);
  web = spawn(process.execPath, [NEXT, "start", "-p", String(WEB_PORT)], { env, stdio: "ignore" });
  await until(async () => (await fetch(WEB)).ok, 30_000);
}, 240_000);

afterAll(() => {
  web?.kill();
  server.closeAllConnections();
  server.close();
});

beforeEach(() => {
  api.mode = "ok";
});

test("API가 꺼져 있어도 페이지가 바로 열린다", async () => {
  api.mode = "dead";
  const started = performance.now();
  const page = await open();
  expect(performance.now() - started).toBeLessThan(1000);
  expect(page).toContain(api.checkedAt);
});

test("토큰이 없거나 틀리면 갱신할 수 없다", async () => {
  const calls = api.calls;
  for (const token of [null, "wrong", "x".repeat(40)]) {
    const response = await revalidate(token);
    expect(response.status).toBe(401);
    expect((await response.json()).error.code).toBe("AUTH_TOKEN_INVALID");
  }
  await open();
  await sleep(500);
  expect(api.calls).toBe(calls);
});

test("갱신 요청 뒤 한 번 열면 그다음 방문자는 새 값을 본다", async () => {
  await change("2026-12-17T02:22:22Z");
  await until(async () => (await open()).includes("2026-12-17T02:22:22Z"), 10_000);
}, 20_000);

test("새로 만들다 실패하면 마지막 화면이 남고, 살아나면 새 값으로 돌아온다", async () => {
  for (const mode of ["error", "dead"] as const) {
    const before = api.checkedAt;
    const calls = api.calls;
    api.mode = mode;
    await change(`2026-12-17T03:33:3${mode === "error" ? 1 : 2}Z`);
    for (let visit = 0; visit < 5; visit += 1) {
      expect(await open()).toContain(before);
      await sleep(400);
    }
    expect(api.calls).toBeGreaterThan(calls);
    api.mode = "ok";
    await until(async () => (await open()).includes(api.checkedAt), 40_000);
  }
}, 100_000);

test("페이지와 자바스크립트에 토큰이 없다", async () => {
  expect(await open()).not.toContain(TOKEN);
  const files = readdirSync(".next/static", { recursive: true, withFileTypes: true });
  const scripts = files.filter((file) => file.isFile() && file.name.endsWith(".js"));
  expect(scripts.length).toBeGreaterThan(0);
  for (const file of scripts) {
    expect(readFileSync(join(file.parentPath, file.name), "utf8")).not.toContain(TOKEN);
  }
});

async function open(): Promise<string> {
  const response = await fetch(WEB);
  expect(response.status).toBe(200);
  return response.text();
}

function revalidate(token: string | null): Promise<Response> {
  const headers: HeadersInit = token ? { Authorization: `Bearer ${token}` } : {};
  return fetch(`${WEB}/api/revalidate`, { method: "POST", headers });
}

async function change(checkedAt: string): Promise<void> {
  api.checkedAt = checkedAt;
  expect((await revalidate(TOKEN)).status).toBe(200);
  await open();
}

async function until(check: () => Promise<boolean>, timeout: number): Promise<void> {
  const deadline = Date.now() + timeout;
  while (Date.now() < deadline) {
    if (await check().catch(() => false)) return;
    await sleep(250);
  }
  throw new Error(`${timeout}ms 안에 바뀌지 않음`);
}

// 같은 프로세스에 가짜 API가 있어서 동기 실행을 쓰면 빌드가 멈춘다
function run(args: string[], env: NodeJS.ProcessEnv): Promise<void> {
  return new Promise((done, fail) => {
    let output = "";
    const child = spawn(process.execPath, args, { env });
    child.stdout.on("data", (chunk) => (output += chunk));
    child.stderr.on("data", (chunk) => (output += chunk));
    child.on("exit", (code) => (code === 0 ? done() : fail(new Error(output))));
  });
}

function sleep(ms: number): Promise<void> {
  return new Promise((done) => setTimeout(done, ms));
}
