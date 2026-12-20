import { createInterface } from "node:readline";

export function simplePrompts() {
  const input = createInterface({
    input: process.stdin,
    terminal: false,
    crlfDelay: Infinity,
  });
  const lines = input[Symbol.asyncIterator]();
  const end = Symbol("end of input");

  async function ask(message: string) {
    console.log(message);
    const line = await lines.next();
    if (line.done) throw end;
    return line.value.trim();
  }

  return {
    intro: console.log,
    outro: console.log,
    async select({
      message,
      options,
    }: {
      message: string;
      options: { value: string; label: string }[];
    }) {
      console.log(message);
      options.forEach(({ label }, index) =>
        console.log(`${index + 1}. ${label}`),
      );
      while (true) {
        const answer = await ask(`Enter a number (1-${options.length}):`);
        const choice = options.find((_, index) => String(index + 1) === answer);
        if (choice) return choice.value;
      }
    },
    async text({
      message,
      validate,
    }: {
      message: string;
      validate: (value: string) => string | undefined;
    }) {
      while (true) {
        const answer = await ask(message + " (blank to cancel):");
        if (!answer) return undefined;
        const error = validate(answer);
        if (!error) return answer;
        console.log(error);
      }
    },
    async confirm({ message }: { message: string }) {
      const answer = await ask(message + " [y/N]");
      return /^(y|yes)$/i.test(answer);
    },
    end,
    close: () => input.close(),
  };
}
