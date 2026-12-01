// Offline preflight only: install before the unchanged production bridge imports fetch.
// Never delegates to any original transport. Synthetic data only.
import assert from 'node:assert/strict';
globalThis.fetch = async (_input, init) => {
  const body = JSON.parse(init.body);
  assert.equal(body.model, 'deepseek-v4.1-flash');
  assert.equal(body.max_tokens, 1200);
  assert.equal(body.messages.length, 2);
  assert.equal(body.messages[0].content, 'Offline preflight system');
  assert.equal(body.messages[1].content, 'Offline preflight input');
  const content = JSON.stringify({artifact:{amount:1,decision:'release',evidence:['offline.csv']}});
  const chunks = [
    {id:'offline', object:'chat.completion.chunk', model:body.model,
     choices:[{index:0,delta:{role:'assistant',content},finish_reason:null}]},
    {id:'offline', object:'chat.completion.chunk', model:body.model,
     choices:[{index:0,delta:{},finish_reason:'stop'}],
     usage:{prompt_tokens:1,completion_tokens:1,total_tokens:2}}
  ];
  return new Response(chunks.map(item=>'data: '+JSON.stringify(item)+'\n\n').join('')+'data: [DONE]\n\n',
    {status:200, headers:{'content-type':'text/event-stream'}});
};
