import { createInterface } from "node:readline";
import { ask } from "../water-pi.mjs";

for await (const rawLine of createInterface({ input: process.stdin, crlfDelay: Infinity })) {
  const trimmed = rawLine.trim();
  if (!trimmed) continue;
  const req = JSON.parse(trimmed);
  const id = req.id ?? null;
  const system = String(req.system ?? "");
  const user = String(req.user ?? "");
  const inputLimit = Number.isFinite(req.inputLimit) ? Number(req.inputLimit) : 24000;
  try {
    const result = await ask(system, user, inputLimit);
    process.stdout.write(JSON.stringify({ id, ...result }) + "\n");
  } catch (error) {
    process.stdout.write(
      JSON.stringify({
        id,
        stop: "error",
        hostError: error?.name ?? "Error",
        errorMessage: String(error?.message ?? error),
        calls: null,
        sent: null,
        usage: null,
        output: "",
      }) + "\n"
    );
  }
}
