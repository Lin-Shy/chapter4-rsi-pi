import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { mkdir, mkdtemp, readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createAgentSession, createExtensionRuntime, ModelRuntime, SessionManager, SettingsManager } from "@earendil-works/pi-coding-agent";

const project = path.dirname(fileURLToPath(import.meta.url));
const runs = path.join(project, ".runs");
await mkdir(runs, { recursive: true });
const run = await mkdtemp(path.join(runs, "probe-"));
const cwd = path.join(run, "workspace");
const agentDir = path.join(run, "user-agent");
for (const dir of [cwd, agentDir]) {
  await mkdir(dir);
  await writeFile(path.join(dir, "AGENTS.md"), "UNREQUESTED_CONTEXT_SENTINEL");
}
await writeFile(path.join(run, "rejected.txt"), "REJECTED_V2");
const hash = text => createHash("sha256").update(text).digest("hex");
const results = [];
for (const version of ["v0", "v1", "v1"]) {
  const prompt = await readFile(path.join(project, "fixtures", version + ".txt"), "utf8");
  const resourceLoader = {
    getExtensions: () => ({ extensions: [], errors: [], runtime: createExtensionRuntime() }),
    getSkills: () => ({ skills: [], diagnostics: [] }),
    getPrompts: () => ({ prompts: [], diagnostics: [] }),
    getThemes: () => ({ themes: [], diagnostics: [] }),
    getAgentsFiles: () => ({ agentsFiles: [] }),
    getSystemPrompt: () => prompt,
    getSystemPromptSource: () => undefined,
    getAppendSystemPrompt: () => [],
    getAppendSystemPromptSources: () => [],
    extendResources() {},
    async reload() {},
  };
  const modelRuntime = await ModelRuntime.create({
    authPath: path.join(agentDir, "auth.json"), modelsPath: path.join(agentDir, "models.json"),
  });
  const { session } = await createAgentSession({
    cwd, agentDir, resourceLoader, modelRuntime, tools: [],
    sessionManager: SessionManager.inMemory(cwd), settingsManager: SettingsManager.inMemory(),
  });
  try {
    const effective = session.systemPrompt;
    assert.ok(effective.includes(prompt.trim()));
    assert.doesNotMatch(effective, /UNREQUESTED_CONTEXT_SENTINEL|REJECTED_V2|graduation-projects 维护说明/);
    assert.ok(!effective.includes(version === "v0" ? "ACCEPTED_V1" : "BASELINE_V0"));
    assert.equal(session.messages.length, 0);
    assert.deepEqual(session.getActiveToolNames(), []);
    results.push({ version, sessionId: session.sessionId, fixtureHash: hash(prompt), effectivePrompt: effective });
  } finally {
    session.dispose();
  }
}
assert.equal(new Set(results.map(row => row.sessionId)).size, results.length);
await writeFile(path.join(run, "result.json"), JSON.stringify(results, null, 2));
console.log("PASS: three fresh sessions, v0 -> v1 -> v1. Evidence:", run);
