import assert from "node:assert/strict";
import {readFile, mkdir, mkdtemp} from "node:fs/promises";
import {parseEnv} from "node:util";
import {fileURLToPath} from "node:url";
import path from "node:path";
import {createAgentSession, createExtensionRuntime, ModelRuntime, SessionManager, SettingsManager} from "@earendil-works/pi-coding-agent";

export const modelId = "deepseek-v4.1-flash";
const home = fileURLToPath(new URL(".",import.meta.url));
const config = parseEnv(await readFile(path.join(home,"../.env.xcm_deepseek"),"utf8"));
const endpoint = new URL(config.XCM_BASE_URL);
assert.equal(endpoint.protocol,"https:");
endpoint.pathname = endpoint.pathname.replace(/\/$/,"").replace(/(?:\/v1)?$/,"/v1");
const root = path.join(home,".runs");
await mkdir(root,{recursive:true});
const scratch = await mkdtemp(path.join(root,"water-"));
const runtime = await ModelRuntime.create({authPath:path.join(scratch,"auth.json"),modelsPath:null,refreshOnCreate:false});
runtime.registerProvider("water-study",{api:"openai-completions",baseUrl:endpoint.href,
  apiKey:config.XCM_DEEPSEEK_API_KEY,models:[{id:modelId,name:modelId,input:["text"],reasoning:false,
    maxTokens:1200,contextWindow:8192,cost:{input:0,output:0,cacheRead:0,cacheWrite:0},
    compat:{supportsDeveloperRole:false,maxTokensField:"max_tokens"}}]});
const model = runtime.getPhysicalModel("water-study",modelId);
assert.ok(model);
const realFetch=globalThis.fetch;

export async function ask(system, user, inputLimit=6500) {
  const resourceLoader={
    getExtensions:()=>({extensions:[],errors:[],runtime:createExtensionRuntime()}),
    getSkills:()=>({skills:[],diagnostics:[]}),getPrompts:()=>({prompts:[],diagnostics:[]}),
    getThemes:()=>({themes:[],diagnostics:[]}),getAgentsFiles:()=>({agentsFiles:[]}),
    getSystemPrompt:()=>system,getSystemPromptSource:()=>undefined,
    getAppendSystemPrompt:()=>[],getAppendSystemPromptSources:()=>[],extendResources(){},async reload(){}
  };
  const settings=SettingsManager.inMemory();
  settings.setRetryEnabled(false);
  settings.setCompactionEnabled(false);
  const {session}=await createAgentSession({cwd:scratch,agentDir:scratch,modelRuntime:runtime,model,thinkingLevel:"off",
    tools:[],resourceLoader,settingsManager:settings,sessionManager:SessionManager.inMemory(scratch)});
  let calls=0, httpStatus=null, sent=null, transportError=null;
  const start=Date.now();
  try {
    assert.equal(session.messages.length,0);
    assert.deepEqual(session.getActiveToolNames(),[]);
    assert.ok(session.systemPrompt.includes(system));
    globalThis.fetch=async (input,init)=>{
      if (++calls>1) throw Error("request budget");
      const url=new URL(typeof input==="string"?input:input.url??input);
      assert.equal(url.href,endpoint.href+"/chat/completions");
      const payload=JSON.parse(init.body);
      assert.equal(payload.model,modelId);
      assert.equal(payload.messages.length,2);
      const context=payload.messages[0].content;
      const systemText=typeof context==="string"?context:context.map(part=>part.text??"").join("\n");
      assert.ok(systemText.includes(system));
      // The fixed wire envelope excludes Pi's local paths, clock and ambient host context.
      payload.messages=[{role:"system",content:system},{role:"user",content:user}];
      assert.ok(Buffer.byteLength(system+user)<=inputLimit);
      payload.max_tokens=1200;
      delete payload.max_completion_tokens;
      payload.temperature=0;
      payload.thinking={type:"disabled"};
      payload.stream_options={include_usage:true};
      sent={model:payload.model,messages:payload.messages,max_tokens:1200,temperature:0,thinking:payload.thinking};
      let res;
      try {
        res=await realFetch(url,{...init,body:JSON.stringify(payload),redirect:"error",
          signal:AbortSignal.any([AbortSignal.timeout(90000),...(init.signal?[init.signal]:[])])});
      } catch(error) {
        const code=error.cause?.code??error.name;
        transportError=/^[A-Za-z0-9_]{1,60}$/.test(String(code))?String(code):"transport";
        throw error;
      }
      httpStatus=res.status;
      return res;
    };
    await session.prompt(user);
    const message=session.messages.at(-1);
    const output=message?.content?.filter?.(p=>p.type==="text").map(p=>p.text).join("")??"";
    const usage=message?.usage;
    return {session:session.sessionId,sent,httpStatus,calls,transportError,ms:Date.now()-start,stop:message?.stopReason,
      usage:usage && {input:usage.input,output:usage.output,cacheRead:usage.cacheRead,cacheWrite:usage.cacheWrite},
      output};
  } finally {globalThis.fetch=realFetch;session.dispose();}
}
