// Runs instead of `bun run db:migrate` in every app's migrate container on shared dev. When the
// database has migrations from another pull request, or the new version can't update it, everything the
// app has stored is deleted and replaced with demo data. dev_images.py puts this file in the dev stacks.
import { S3Client, SQL } from "bun";

const { DATABASE_URL, ENVIRONMENT, RESET_REQUEST } = process.env;
// Hub's demo data needs BETTER_AUTH_SECRET, but its db:migrate only runs without it: the API has that
// setting, and the job that migrates doesn't.
const { BETTER_AUTH_SECRET: _, ...migrationEnv } = process.env;
if (ENVIRONMENT !== "development") throw new Error("This runs only on shared dev.");

const sql = new SQL(DATABASE_URL!, { max: 1 });
const bucket = new S3Client();

function run(script: "db:migrate" | "db:seed:demo") {
  const env = script === "db:migrate" ? migrationEnv : process.env;
  return Bun.spawnSync(["bun", "run", script], { env, stdio: ["ignore", "inherit", "inherit"] }).success;
}

/** Whether the database has a migration that this version doesn't. */
async function hasLeftovers() {
  const known = new Set<string>();
  for await (const file of new Bun.Glob("drizzle/**/*.sql").scan()) {
    known.add(new Bun.CryptoHasher("sha256").update(await Bun.file(file).bytes()).digest("hex"));
  }
  if (known.size === 0) throw new Error("Found no migrations in this version.");
  const [{ ledger }] = await sql`select to_regclass('drizzle.__drizzle_migrations') as ledger`;
  if (!ledger) return false;
  const applied: { hash: string }[] = await sql`select hash from drizzle.__drizzle_migrations`;
  return applied.some(({ hash }) => !known.has(hash));
}

/** What the last reset left on the schema, or nothing if this script never filled the database. */
async function lastReset(): Promise<string | null> {
  const [{ comment }] = await sql`
    select obj_description(to_regnamespace('public'), 'pg_namespace') as comment
  `;
  return comment?.startsWith("Demo data") ? comment : null;
}

const resetComment = `Demo data ${RESET_REQUEST ?? ""}`.trim();

/** Why this version needs a new start, or nothing. */
async function reasonToReset() {
  const last = await lastReset();
  if (!last) return "The database doesn't have the demo data yet";
  if (RESET_REQUEST && last !== resetComment) return "Someone asked for it";
  if (await hasLeftovers()) return "The database has migrations that this version doesn't have";
}

async function missingForDemoData() {
  const { scripts } = await Bun.file("package.json").json();
  if (!scripts["db:seed:demo"]) return "this version has no db:seed:demo";
  const empty = Object.keys(process.env).filter((name) => name.startsWith("DEMO_") && !process.env[name]);
  if (empty.length) return `${empty.join(" and ")} must be set`;
}

async function deleteEverything() {
  // The endpoint only exists on dev's network, so elsewhere this fails before anything is deleted.
  for (;;) {
    const { contents = [] } = await bucket.list();
    if (contents.length === 0) break;
    await Promise.all(contents.map(({ key }) => bucket.delete(key)));
  }
  await sql.begin(async (tx) => {
    // The postgres stack made the drizzle schema, out of reach for the app's own role. Keep it.
    const schemas: { name: string }[] = await tx`
      select nspname as name from pg_namespace
      where nspname not like 'pg\\_%' and nspname not in ('information_schema', 'drizzle')
    `;
    for (const { name } of schemas) await tx`drop schema ${tx(name)} cascade`;
    await tx`drop table if exists drizzle.__drizzle_migrations`;
    await tx`create schema public`;
  });
}

async function startOver(reason: string) {
  console.log(`${reason}. Deleting everything and adding demo data.`);
  await deleteEverything();
  if (!run("db:migrate")) throw new Error("The migrations fail on an empty database.");
  if (!run("db:seed:demo")) throw new Error("The demo data could not be added. The next deployment tries again.");
  await sql.unsafe(`comment on schema public is '${resetComment.replaceAll("'", "''")}'`);
}

const reason = await reasonToReset();
const missing = await missingForDemoData();
if (missing) {
  if (reason) console.warn(`${reason}, but it can't start over: ${missing}. Keeping the data.`);
  if (!run("db:migrate")) throw new Error("The migrations failed.");
} else if (reason) {
  await startOver(reason);
} else if (!run("db:migrate")) {
  await startOver("The migrations failed on the existing data");
}
// The browser's explicit table grants are lost when the reset recreates schemas. The
// database owner refreshes them using the same allowlist as provision, only if the DEV
// role was deliberately enabled there. Older installations without this routine still work.
const [{ grantFunction, browserEnabled }] = await sql`
  SELECT to_regprocedure('drizzle.refresh_browser_grants(text)') IS NOT NULL AS "grantFunction",
    EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'csk_browser_dev' AND rolcanlogin) AS "browserEnabled"
`;
if (grantFunction) {
  await sql`SELECT drizzle.refresh_browser_grants(${browserEnabled ? "csk_browser_dev" : ""})`;
}
await sql.close();
