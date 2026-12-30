// TEST_DATABASE_URL=postgres://postgres:…@localhost:5432/postgres bun test dev/
import { afterAll, beforeEach, expect, test } from "bun:test";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { SQL } from "bun";

const adminUrl = process.env.TEST_DATABASE_URL;
if (!adminUrl) throw new Error("Set TEST_DATABASE_URL to a PostgreSQL superuser's address.");
const admin = new SQL(adminUrl);
const owner = "dev_reset_test";
const url = new URL(adminUrl);
Object.assign(url, { username: owner, password: owner, pathname: `/${owner}` });
const app = mkdtempSync(join(tmpdir(), "dev-reset-"));

let objects: string[] = [];
const storage = Bun.serve({
  port: 0,
  fetch(request) {
    const { pathname } = new URL(request.url);
    if (request.method === "DELETE") {
      objects = objects.filter((key) => pathname !== `/bucket/${key}`);
      return new Response(null, { status: 204 });
    }
    const contents = objects.map((key) => `<Contents><Key>${key}</Key></Contents>`).join("");
    return new Response(
      `<?xml version="1.0"?><ListBucketResult><Name>bucket</Name><IsTruncated>false</IsTruncated>${contents}</ListBucketResult>`,
      { headers: { "content-type": "application/xml" } },
    );
  },
});

// Stands in for an app image: applies drizzle/*.sql the way Drizzle records them.
const migrateScript = `
  import { SQL } from "bun";
  const sql = new SQL(process.env.DATABASE_URL);
  await sql.unsafe("create schema if not exists drizzle; create table if not exists drizzle.__drizzle_migrations (id serial, hash text)");
  for (const name of [...new Bun.Glob("drizzle/*.sql").scanSync()].sort()) {
    const text = await Bun.file(name).text();
    const hash = new Bun.CryptoHasher("sha256").update(text).digest("hex");
    if ((await sql\`select from drizzle.__drizzle_migrations where hash = \${hash}\`).length) continue;
    await sql.unsafe(text);
    await sql\`insert into drizzle.__drizzle_migrations (hash) values (\${hash})\`;
  }
  await sql.close();
`;
const seedScript = `
  import { SQL } from "bun";
  const sql = new SQL(process.env.DATABASE_URL);
  await sql.unsafe("insert into songs values ('demo')");
  await sql.close();
`;

async function image(migrations: Record<string, string>, seed = "bun seed.ts", migrate = "bun migrate.ts") {
  rmSync(join(app, "drizzle"), { recursive: true, force: true });
  for (const [name, text] of Object.entries(migrations)) await Bun.write(join(app, "drizzle", `${name}.sql`), text);
  await Bun.write(join(app, "migrate.ts"), migrateScript);
  await Bun.write(join(app, "seed.ts"), seedScript);
  const scripts = { "db:migrate": migrate, ...(seed && { "db:seed:demo": seed }) };
  await Bun.write(join(app, "package.json"), JSON.stringify({ scripts }));
}

async function deploy(env: Record<string, string> = {}) {
  const child = Bun.spawn(["bun", join(import.meta.dir, "migrate.ts")], {
    cwd: app,
    env: {
      PATH: process.env.PATH!,
      ENVIRONMENT: "development",
      DATABASE_URL: url.href,
      S3_ENDPOINT: storage.url.origin,
      S3_REGION: "garage",
      S3_BUCKET: "bucket",
      S3_ACCESS_KEY_ID: "key",
      S3_SECRET_ACCESS_KEY: "secret",
      ...env,
    },
    stdout: "ignore",
    stderr: "ignore",
  });
  return (await child.exited) === 0;
}

async function query(text: string) {
  const sql = new SQL(url.href);
  try {
    return (await sql.unsafe(text)).map((row: object) => Object.values(row)[0]);
  } finally {
    await sql.close();
  }
}

const songs = () => query("select title from songs order by title");
const first = { "0000": "create table songs (title text)" };
const pullRequest = { ...first, "0001": "create schema extra; create table extra.verses ()" };

beforeEach(async () => {
  await admin.unsafe(`drop database if exists ${owner} with (force)`);
  await admin.unsafe(`drop role if exists ${owner}_app`);
  await admin.unsafe(`drop role if exists ${owner}`);
  await admin.unsafe(`create role ${owner} login password '${owner}'`);
  await admin.unsafe(`create role ${owner}_app`);
  await admin.unsafe(`create database ${owner} owner ${owner}`);
  const sql = new SQL(url.href);
  // As infrastructure/postgres sets it up.
  await sql.unsafe(`create schema drizzle; alter default privileges grant usage on schemas to ${owner}_app;
    alter default privileges grant select, insert, update, delete on tables to ${owner}_app`);
  await sql.close();
  objects = ["old/image.jpg", "old/sound.mp3"];
  await image(first);
});

afterAll(async () => {
  await admin.unsafe(`drop database if exists ${owner} with (force)`);
  await admin.unsafe(`drop role if exists ${owner}_app`);
  await admin.unsafe(`drop role if exists ${owner}`);
  await admin.close();
  storage.stop(true);
  rmSync(app, { recursive: true });
});

test("replaces the data that was there before the first demo data, once", async () => {
  await query("create table songs (title text)");
  await query("insert into songs values ('real')");
  expect(await deploy()).toBe(true);
  expect(await songs()).toEqual(["demo"]);
  expect(objects).toEqual([]);

  await query("insert into songs values ('mine')");
  objects = ["mine.jpg"];
  expect(await deploy()).toBe(true);
  expect(await songs()).toEqual(["demo", "mine"]);
  expect(objects).toEqual(["mine.jpg"]);
});

test("keeps the data when a version only adds migrations", async () => {
  await deploy();
  await query("insert into songs values ('mine')");
  await image(pullRequest);
  expect(await deploy()).toBe(true);
  expect(await songs()).toEqual(["demo", "mine"]);
});

test("starts over when another pull request's migrations are left behind", async () => {
  await image(pullRequest);
  await deploy();
  await query("insert into songs values ('mine')");
  await image(first);
  expect(await deploy()).toBe(true);
  expect(await songs()).toEqual(["demo"]);
  expect(await query("select to_regnamespace('extra')::text")).toEqual([null]);
  expect(await query("select count(*)::int from drizzle.__drizzle_migrations")).toEqual([1]);
});

test("the app's own role can use the new tables, but not the list of migrations", async () => {
  await deploy();
  const can = (table: string) => `has_schema_privilege('${owner}_app', '${table.split(".")[0]}', 'usage')`;
  expect(await query(`select ${can("public.songs")}`)).toEqual([true]);
  expect(await query(`select has_table_privilege('${owner}_app', 'public.songs', 'insert')`)).toEqual([true]);
  expect(await query(`select ${can("drizzle.__drizzle_migrations")}`)).toEqual([false]);
});

test("starts over when a migration doesn't fit the data", async () => {
  await deploy();
  await query("insert into songs values (null)");
  await image({ ...first, "0001": "alter table songs alter column title set not null" });
  expect(await deploy()).toBe(true);
  expect(await songs()).toEqual(["demo"]);
});

test("starts over once for each request", async () => {
  await deploy();
  await query("insert into songs values ('mine')");
  expect(await deploy({ RESET_REQUEST: "123" })).toBe(true);
  expect(await songs()).toEqual(["demo"]);
  await query("insert into songs values ('mine')");
  expect(await deploy({ RESET_REQUEST: "123" })).toBe(true);
  expect(await songs()).toEqual(["demo", "mine"]);
});

test("gives BETTER_AUTH_SECRET to the demo data, but not to the migrations", async () => {
  await image(first, "test -n \"$BETTER_AUTH_SECRET\" && bun seed.ts", "test -z \"$BETTER_AUTH_SECRET\" && bun migrate.ts");
  expect(await deploy({ BETTER_AUTH_SECRET: "secret" })).toBe(true);
  expect(await songs()).toEqual(["demo"]);
});

test("passes optional DEV service credentials only to the demo seed", async () => {
  const pair = JSON.stringify({ clientId: "fixture-id", clientSecret: "fixture-secret" });
  const bookiePair = JSON.stringify({ clientId: "bookie-fixture-id", clientSecret: "bookie-fixture-secret" });
  await image(first, 'test -n "$DEMO_OPS_SERVICE_CLIENT" && test -n "$DEMO_BOOKIE_SERVICE_CLIENT" && bun seed.ts',
    'test -z "$DEMO_OPS_SERVICE_CLIENT" && test -z "$DEMO_BOOKIE_SERVICE_CLIENT" && bun migrate.ts');
  expect(await deploy({ DEMO_OPS_SERVICE_CLIENT: pair, DEMO_BOOKIE_SERVICE_CLIENT: bookiePair })).toBe(true);
  expect(await songs()).toEqual(["demo"]);
});

test("an empty service pair does not block demo resets when Bookie sign-in is not configured", async () => {
  expect(await deploy({ DEMO_PASSWORD: "fixture", DEMO_SIGN_IN_CLIENTS: "utantill,https://example.test,login-id,login-secret", DEMO_OPS_SERVICE_CLIENT: "", DEMO_BOOKIE_SERVICE_CLIENT: "" })).toBe(true);
  expect(await songs()).toEqual(["demo"]);
});

test("keeps DEV data when the configured Bookie login is missing its separate service seed", async () => {
  await deploy();
  await query("insert into songs values ('mine')");
  objects = ["mine.jpg"];
  const env = { RESET_REQUEST: "split-client", DEMO_PASSWORD: "fixture", DEMO_SIGN_IN_CLIENTS: "csk-bookie,https://example.test,login-id,login-secret" };
  expect(await deploy(env)).toBe(true);
  expect(await deploy({ ...env, DEMO_BOOKIE_SERVICE_CLIENT: "" })).toBe(true);
  expect(await songs()).toEqual(["demo", "mine"]);
  expect(objects).toEqual(["mine.jpg"]);
  expect(await deploy({ ...env, DEMO_BOOKIE_SERVICE_CLIENT: '{"clientId":"bookie-id","clientSecret":"bookie-secret"}' })).toBe(true);
  expect(await songs()).toEqual(["demo"]);
  expect(objects).toEqual([]);
});

test("tries again after the demo data failed", async () => {
  await image(first, "exit 1");
  expect(await deploy()).toBe(false);
  await image(first);
  expect(await deploy()).toBe(true);
  expect(await songs()).toEqual(["demo"]);
});

test("keeps everything when it can't add demo data", async () => {
  await query("create table drizzle.__drizzle_migrations (id serial, hash text)");
  await query("insert into drizzle.__drizzle_migrations (hash) values ('left behind')");
  expect(await deploy({ DEMO_PASSWORD: "" })).toBe(true);
  await image(first, "");
  expect(await deploy()).toBe(true);
  expect(await songs()).toEqual([]);
  expect(objects).toHaveLength(2);
});

test("deletes nothing outside dev, or without dev's storage", async () => {
  await query("create table songs (title text)");
  await query("insert into songs values ('real')");
  expect(await deploy({ ENVIRONMENT: "production" })).toBe(false);
  expect(await deploy({ S3_ENDPOINT: "http://csk-dev-garage.invalid:3900" })).toBe(false);
  expect(await songs()).toEqual(["real"]);
});

test("database browser default grants cover tables recreated by a DEV reset", async () => {
  await admin.unsafe("drop role if exists csk_browser_dev; create role csk_browser_dev nologin");
  try {
    await query(`alter default privileges grant usage on schemas to csk_browser_dev;
      alter default privileges grant select, insert, update, delete on tables to csk_browser_dev;
      alter default privileges grant usage, select, update on sequences to csk_browser_dev`);
    const hasAccess = () => query("select has_table_privilege('csk_browser_dev', 'public.songs', 'delete')");
    expect(await deploy()).toBe(true);
    expect(await hasAccess()).toEqual([true]);
    expect(await deploy({ RESET_REQUEST: "browser-test" })).toBe(true);
    expect(await hasAccess()).toEqual([true]);
    expect(await query("select has_schema_privilege('csk_browser_dev', 'drizzle', 'usage')")).toEqual([false]);
    expect(await query("select rolcanlogin from pg_roles where rolname = 'csk_browser_dev'")).toEqual([false]);
  } finally {
    await query(`alter default privileges revoke all on schemas from csk_browser_dev;
      alter default privileges revoke all on tables from csk_browser_dev;
      alter default privileges revoke all on sequences from csk_browser_dev;
      revoke all on schema public, drizzle from csk_browser_dev;
      revoke all on all tables in schema public, drizzle from csk_browser_dev;
      revoke all on all sequences in schema public, drizzle from csk_browser_dev`);
    await admin.unsafe("drop role if exists csk_browser_dev");
  }
});
