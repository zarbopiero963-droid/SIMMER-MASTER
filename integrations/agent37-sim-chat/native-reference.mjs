import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { createRequire } from 'node:module';
import { fileURLToPath,pathToFileURL } from 'node:url';
const dir=path.dirname(fileURLToPath(import.meta.url));
const root=path.join(os.homedir(),'simmer-official-mcp.ZHPA1p','node_modules','simmer-mcp');

export async function reference(name,args={},invoke) {
 const slug=args.slug;
 if(!['list_skills','get_skill_docs'].includes(name)||Object.keys(args).some(k=>k!=='slug')||
    (name==='list_skills'&&Object.keys(args).length)||
    (name==='get_skill_docs'&&(typeof slug!=='string'||!/^[a-z0-9][a-z0-9_-]{0,62}$/.test(slug))))throw Error('Invalid reference request');
 const out=await (invoke??native)(name,args);
 if(out.isError||out.content?.length!==1||out.content[0]?.type!=='text'||
    typeof out.content[0].text!=='string'||out.content[0].text.length>250000)throw Error('Reference unavailable');
 const text=out.content[0].text;
 if(name==='get_skill_docs')return {kind:'native_reference_untrusted_text',slug,
   document:text.slice(0,12000),truncated:text.length>12000};
 const list=JSON.parse(text);
 if(!Array.isArray(list)||list.length>100)throw Error('Invalid skill list');
 return {kind:'native_reference',items:list.map(x=>({slug:x.slug,name:x.name,
    description:typeof x.description==='string'?x.description.slice(0,250):undefined,version:x.version,tier:x.tier}))};
}

async function native(name,args) {
 const manifest=JSON.parse(fs.readFileSync(path.join(root,'package.json'),'utf8'));
 if(manifest.name!=='simmer-mcp'||manifest.version!=='3.5.13'||
    manifest.bin?.['simmer-mcp']!=='./dist/mcp-server.js')throw Error('Package mismatch');
 const req=createRequire(path.join(root,'package.json'));
 const {Client}=await import(pathToFileURL(req.resolve('@modelcontextprotocol/sdk/client/index.js')));
 const {StdioClientTransport}=await import(pathToFileURL(req.resolve('@modelcontextprotocol/sdk/client/stdio.js')));
 const guard='data:text/javascript,globalThis.fetch=()=>{throw%20Error(%22Reference%20network%20denied%22)}';
 const transport=new StdioClientTransport({command:process.execPath,
  args:['--import',guard,path.join(root,'dist','mcp-server.js')],
  cwd:dir,env:{PATH:'/usr/bin:/bin',HOME:dir,SIMMER_API_KEY:'',SIMMER_MCP_ALLOW_LIVE:'false'},stderr:'ignore'});
 const client=new Client({name:'simmer-chat-reference',version:'1.0.0'});
 try{
  await client.connect(transport,{timeout:5000});
  return await client.callTool({name,arguments:args},undefined,{timeout:5000});
 }finally{await client.close();}
}
