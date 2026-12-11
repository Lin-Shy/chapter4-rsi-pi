import assert from "node:assert/strict";
import { createInterface } from "node:readline";
import { readFile, mkdir, mkdtemp } from "node:fs/promises";
import { parseEnv } from "node:util";
import { fileURLToPath } from "node:url";
import path from "node:path";
import {
  createAgentSession,
  createExtensionRuntime,
  ModelRuntime,
  SessionManager,
  SettingsManager,
} from "@earendil-works/pi-coding-agent";

const DEFAULT_MODEL_ID = process.env.CH4_V3_MODEL_ID || "deepseek-v4.1-flash";
const DEFAULT_MAX_TOKENS = 4096;
const MAX_MODEL_OUTPUT_CAP = 8192;
const CONTEXT_WINDOW = 32768;

const here = fileURLToPath(new URL(".", import.meta.url));
const projectRoot = path.resolve(here, "..");
const config = parseEnv(await readFile(path.join(projectRoot, "../.env.xcm_deepseek"), "utf8"));
const endpoint = new URL(config.XCM_BASE_URL);
assert.equal(endpoint.protocol, "https:");
endpoint.pathname = endpoint.pathname.replace(/\/$/, "").replace(/(?:\/v1)?$/, "/v1");

const runsRoot = path.join(projectRoot, ".runs");
await mkdir(runsRoot, { recursive: true });
const scratch = await mkdtemp(path.join(runsRoot, "v3-pi-"));

const runtime = await ModelRuntime.create({
  authPath: path.join(scratch, "auth.json"),
  modelsPath: null,
  refreshOnCreate: false,
});

runtime.registerProvider("ch4-v3-study", {
  api: "openai-completions",
  baseUrl: endpoint.href,
  apiKey: config.XCM_DEEPSEEK_API_KEY,
  models: [
    {
      id: DEFAULT_MODEL_ID,
      name: DEFAULT_MODEL_ID,
      input: ["text"],
      reasoning: false,
      maxTokens: MAX_MODEL_OUTPUT_CAP,
      contextWindow: CONTEXT_WINDOW,
      cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 },
      compat: { supportsDeveloperRole: false, maxTokensField: "max_tokens" },
    },
  ],
});

const physicalModel = runtime.getPhysicalModel("ch4-v3-study", DEFAULT_MODEL_ID);
assert.ok(physicalModel);
const realFetch = globalThis.fetch;

export async function askV3({
  system,
  user,
  maxTokens = DEFAULT_MAX_TOKENS,
  temperature = 0,
  inputLimit = 48000,
}) {
  const resourceLoader = {
    getExtensions: () => ({ extensions: [], errors: [], runtime: createExtensionRuntime() }),
    getSkills: () => ({ skills: [], diagnostics: [] }),
    getPrompts: () => ({ prompts: [], diagnostics: [] }),
    getThemes: () => ({ themes: [], diagnostics: [] }),
    getAgentsFiles: () => ({ agentsFiles: [] }),
    getSystemPrompt: () => system,
    getSystemPromptSource: () => undefined,
    getAppendSystemPrompt: () => [],
    getAppendSystemPromptSources: () => [],
    extendResources() {},
    async reload() {},
  };

  const settings = SettingsManager.inMemory();
  settings.setRetryEnabled(false);
  settings.setCompactionEnabled(false);

  const { session } = await createAgentSession({
    cwd: scratch,
    agentDir: scratch,
    modelRuntime: runtime,
    model: physicalModel,
    thinkingLevel: "off",
    tools: [],
    resourceLoader,
    settingsManager: settings,
    sessionManager: SessionManager.inMemory(scratch),
  });

  let calls = 0;
  let httpStatus = null;
  let sent = null;
  let transportError = null;
  const start = Date.now();

  try {
    assert.equal(session.messages.length, 0);
    assert.deepEqual(session.getActiveToolNames(), []);
    assert.ok(session.systemPrompt.includes(system));

    globalThis.fetch = async (input, init) => {
      if (++calls > 1) throw Error("single_request_budget_per_ask");
      const url = new URL(typeof input === "string" ? input : input.url ?? input);
      assert.equal(url.href, endpoint.href + "/chat/completions");

      const payload = JSON.parse(init.body);
      payload.messages = [
        { role: "system", content: system },
        { role: "user", content: user },
      ];
      assert.ok(Buffer.byteLength(system + user, "utf8") <= inputLimit);
      payload.max_tokens = maxTokens;
      delete payload.max_completion_tokens;
      payload.temperature = temperature;
      payload.thinking = { type: "disabled" };
      payload.stream_options = { include_usage: true };

      sent = {
        model: payload.model,
        max_tokens: maxTokens,
        temperature,
        thinking: payload.thinking,
      };

      let res;
      try {
        res = await realFetch(url, {
          ...init,
          body: JSON.stringify(payload),
          redirect: "error",
          signal: AbortSignal.any([
            AbortSignal.timeout(120000),
            ...(init.signal ? [init.signal] : []),
          ]),
        });
      } catch (error) {
        const code = error.cause?.code ?? error.name;
        transportError = /^[A-Za-z0-9_]{1,60}$/.test(String(code)) ? String(code) : "transport";
        throw error;
      }
      httpStatus = res.status;
      return res;
    };

    await session.prompt(user);
    const message = session.messages.at(-1);
    const output =
      message?.content?.filter?.((p) => p.type === "text").map((p) => p.text).join("") ?? "";
    const usage = message?.usage;
    return {
      session: session.sessionId,
      sent,
      httpStatus,
      calls,
      transportError,
      ms: Date.now() - start,
      stop: message?.stopReason,
      usage: usage && {
        input: usage.input,
        output: usage.output,
        cacheRead: usage.cacheRead,
        cacheWrite: usage.cacheWrite,
      },
      output,
    };
  } finally {
    globalThis.fetch = realFetch;
    session.dispose();
  }
}

if (process.argv[2] === "--smoke-offline") {
  process.stdout.write(
    JSON.stringify({
      ok: true,
      modelId: DEFAULT_MODEL_ID,
      maxTokens: MAX_MODEL_OUTPUT_CAP,
      contextWindow: CONTEXT_WINDOW,
      zeroNetworkCalls: true,
    }) + "\n"
  );
  process.exit(0);
}

for await (const rawLine of createInterface({ input: process.stdin, crlfDelay: Infinity })) {
  const trimmed = rawLine.trim();
  if (!trimmed) continue;
  const req = JSON.parse(trimmed);
  const id = req.id ?? null;
  try {
    const result = await askV3({
      system: String(req.system ?? ""),
      user: String(req.user ?? ""),
      maxTokens: Number.isFinite(req.maxTokens) ? Number(req.maxTokens) : DEFAULT_MAX_TOKENS,
      temperature: Number.isFinite(req.temperature) ? Number(req.temperature) : 0,
      inputLimit: Number.isFinite(req.inputLimit) ? Number(req.inputLimit) : 48000,
    });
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
