// Read-only route diagnostics. No authorization headers, model prompts or completion POSTs.
import {readFile,writeFile,mkdir} from 'node:fs/promises';
import {parseEnv} from 'node:util';
import {lookup} from 'node:dns/promises';
import tls from 'node:tls';
import {createHash} from 'node:crypto';

const configuration=parseEnv(await readFile(new URL('../.env.xcm_deepseek',import.meta.url),'utf8'));
const endpoint=new URL(configuration.XCM_BASE_URL);
if(endpoint.protocol!=='https:' || endpoint.username || endpoint.password) throw Error('Unexpected endpoint configuration');
const errorCode=error=>/^[A-Za-z0-9_]+$/.test(String(error?.cause?.code??error?.code??error?.name))
  ?String(error?.cause?.code??error?.code??error?.name):'unclassified';
const observations=[];
for(let round=1;round<=3;round++){
  const row={round,utc:new Date().toISOString()};
  let start=Date.now();
  try{
    const addresses=await lookup(endpoint.hostname,{all:true});
    row.dns={passed:true,ms:Date.now()-start,address_count:addresses.length,
      families:[...new Set(addresses.map(x=>x.family))]};
  }catch(error){row.dns={passed:false,ms:Date.now()-start,error_code:errorCode(error)};}
  start=Date.now();
  row.tls=await new Promise(resolve=>{
    let done=false;
    const finish=result=>{if(done)return;done=true;socket.destroy();resolve({...result,ms:Date.now()-start});};
    const socket=tls.connect({host:endpoint.hostname,port:Number(endpoint.port||443),servername:endpoint.hostname,
      rejectUnauthorized:true},()=>finish({passed:socket.authorized,protocol:socket.getProtocol()}));
    socket.setTimeout(8000,()=>finish({passed:false,error_code:'DIAGNOSTIC_TLS_TIMEOUT'}));
    socket.on('error',error=>finish({passed:false,error_code:errorCode(error)}));
  });
  // Same Node global fetch as the production bridge, but HEAD to public root, no credentials or body.
  start=Date.now();
  try{
    const response=await fetch(endpoint.origin+'/',{method:'HEAD',redirect:'manual',signal:AbortSignal.timeout(12000)});
    row.unauthenticated_root_head={transport_passed:true,status:response.status,ms:Date.now()-start};
    await response.body?.cancel();
  }catch(error){row.unauthenticated_root_head={transport_passed:false,error_code:errorCode(error),ms:Date.now()-start};}
  observations.push(row);
}
const result={utc:new Date().toISOString(),node_version:process.version,bundled_undici:process.versions.undici,
  destination_identity_sha256:createHash('sha256').update(endpoint.origin).digest('hex'),
  configuration:{https:true,credential_present:!!configuration.XCM_DEEPSEEK_API_KEY,
    proxy_environment_present:['HTTP_PROXY','HTTPS_PROXY','ALL_PROXY','http_proxy','https_proxy','all_proxy'].some(k=>!!process.env[k]),
    node_use_env_proxy:process.env.NODE_USE_ENV_PROXY==='1',
    node_options_use_env_proxy:(process.env.NODE_OPTIONS??'').includes('--use-env-proxy'),
    extra_ca_configured:!!process.env.NODE_EXTRA_CA_CERTS},
  observations,completion_requests:0,credentials_sent:false,root_cause_identified:false,
  scope:'Current DNS/TLS/public-root HEAD only; does not test authenticated inference or reconstruct failed connection'};
const folder=new URL('./evidence/connection-diagnostic-20261122/',import.meta.url);
await mkdir(folder,{recursive:true});
await writeFile(new URL('route-observations.json',folder),JSON.stringify(result,null,2),{flag:'wx'});
console.log(JSON.stringify(result));
