import * as clack from "@clack/prompts";
import { simplePrompts } from "./simple-prompts";

export function targetLabel(
  origin: string | undefined,
  production: string[],
  staging: string,
) {
  const host = origin && URL.canParse(origin) ? new URL(origin).hostname : "";
  if (production.includes(host)) return "PRODUCTION";
  if (host === staging) return "STAGING";
  if (host === "localhost" || host === "127.0.0.1") return "LOCAL";
  return "UNKNOWN — verify the target before making changes";
}

export interface Command {
  group: string;
  id: string;
  label: string;
  effect?: string;
  argument?: {
    name: string;
    message: string;
    validate: (value: string | undefined) => string | undefined;
  };
  run: (value?: string) => Promise<number | void> | number | void;
}

export async function maintenance(
  app: string,
  target: string,
  commands: Command[],
) {
  const banner = `${app} · ${process.env.APP_VERSION ?? "dev"} · ${target}`;
  function help() {
    console.log(banner);
    console.log(
      "bun cli.ts (interactive terminal) or bun cli.ts --simple (numbered menu)",
    );
    for (const cmd of commands) {
      const usage =
        cmd.id +
        (cmd.argument ? " " + cmd.argument.name : "") +
        (cmd.effect ? " --yes" : "");
      console.log(`bun cli.ts ${usage} — ${cmd.label}`);
    }
  }

  async function execute(cmd: Command, value?: string) {
    try {
      return (await cmd.run(value)) ?? 0;
    } catch {
      console.error(
        `${cmd.label} failed. Check service status and configuration.`,
      );
      return 1;
    }
  }

  async function menu({
    intro,
    outro,
    select,
    text,
    confirm,
  }: typeof clack | ReturnType<typeof simplePrompts>) {
    intro(banner);
    const groups = [...new Set(commands.map((cmd) => cmd.group))];
    while (true) {
      const group = await select({
        message: "Maintenance menu",
        options: [...groups, "Exit"].map((value) => ({ value, label: value })),
      });
      if (clack.isCancel(group) || group === "Exit") break;
      const entries = commands.filter((cmd) => cmd.group === group);
      const id = await select({
        message: group,
        options: [
          ...entries.map((cmd) => ({ value: cmd.id, label: cmd.label })),
          { value: "back", label: "Back" },
        ],
      });
      const cmd = entries.find((entry) => entry.id === id);
      if (!cmd) continue;
      const value = cmd.argument ? await text(cmd.argument) : undefined;
      if (clack.isCancel(value) || (cmd.argument && !value)) continue;
      if (
        cmd.effect &&
        (await confirm({
          message: `${target} · ${cmd.effect}${value ? " for " + value : ""}?`,
          initialValue: false,
        })) !== true
      )
        continue;
      await execute(cmd, value);
    }
    outro("Console closed.");
  }

  const args = process.argv.slice(2);
  if (args.length === 1 && args[0] === "--simple") {
    const prompts = simplePrompts();
    try {
      await menu(prompts);
    } catch (error) {
      if (error !== prompts.end) throw error;
      console.log("Console closed.");
    } finally {
      prompts.close();
    }
    return 0;
  }
  if (!args.length && process.stdin.isTTY && process.stdout.isTTY) {
    await menu(clack);
    return 0;
  }
  if (!args.length || args[0] === "--help") {
    help();
    return 0;
  }
  const confirmed = args.at(-1) === "--yes";
  if (confirmed) args.pop();
  const cmd = commands.find(
    (entry) =>
      Boolean(entry.effect) === confirmed &&
      entry.id === (entry.argument ? args.slice(0, -1) : args).join(" "),
  );
  const value = cmd?.argument ? args.at(-1) : undefined;
  if (!cmd || (cmd.argument && (!value || cmd.argument.validate(value)))) {
    help();
    return 2;
  }
  console.log(banner);
  return execute(cmd, value);
}
