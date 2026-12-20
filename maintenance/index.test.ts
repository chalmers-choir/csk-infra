import { expect, test } from "bun:test";
import { targetLabel } from "./index";

function run(args: string[], input = "") {
  const result = Bun.spawnSync([process.execPath, "fixture.ts", ...args], {
    cwd: import.meta.dir,
    stdin: Buffer.from(input),
  });
  return {
    code: result.exitCode,
    output: result.stdout.toString() + result.stderr.toString(),
  };
}

test("scripted writes require validated input and confirmation and preserve status", () => {
  expect(run([]).output).toContain("change ID --yes");
  expect(run(["change", "42"]).code).toBe(2);
  expect(run(["change", "bad", "--yes"]).code).toBe(2);
  expect(run(["change", "42", "--yes"]).code).toBe(7);
  expect(run(["fail"]).output).not.toContain("private details");
  expect(run(["fail"]).code).toBe(1);
});

test("plain menu validates input and cancels on blank, refusal or EOF", () => {
  for (const end of ["", "n\n", "\n"]) {
    const result = run(["--simple"], "1\n1\nwrong\n42\n" + end);
    expect(result.output).toContain("Invalid ID");
    expect(result.output).not.toContain("Applied");
    expect(result.output).not.toContain("\x1b");
  }
  expect(run(["--simple"], "1\n1\n42\ny\n2\n").output).toContain("Applied 42");
});

test("target labels use exact host matches", () => {
  const label = (url?: string) =>
    targetLabel(url, ["example.org"], "stage.example.org");
  expect(label()).toStartWith("UNKNOWN");
  expect(label("https://example.org.invalid")).toStartWith("UNKNOWN");
  expect(label("https://example.org")).toBe("PRODUCTION");
  expect(label("https://stage.example.org")).toBe("STAGING");
});
