import {mkdir,readFile,writeFile,copyFile} from 'node:fs/promises';
import {resolve} from 'node:path';

const out = process.argv[2];
if (!out) throw new Error('Provide an empty, new output directory');
const root = resolve(out);
const config = JSON.parse(await readFile(new URL('./.openai/hosting.json',import.meta.url),'utf8'));
if (JSON.stringify(config) !== '{"capabilities":["mcp"]}') throw new Error('Offline manifest must declare only MCP');
await mkdir(root,{recursive:false});
await mkdir(resolve(root,'.openai'));
await mkdir(resolve(root,'server'));
await writeFile(resolve(root,'.openai/hosting.json'),JSON.stringify(config)+'\n',{flag:'wx'});
await copyFile(new URL('./worker/index.mjs',import.meta.url),resolve(root,'server/index.js'));
