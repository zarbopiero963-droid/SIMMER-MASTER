import {spawn} from 'node:child_process';
import fs from 'node:fs/promises';
import {constants} from 'node:fs';
import {randomUUID} from 'node:crypto';
import path from 'node:path';
import os from 'node:os';
import {fileURLToPath,pathToFileURL} from 'node:url';
import {defaultDir,streamRead} from './public-stream.mjs';

const file='continuity.json';
const maxSamples=1500;
const intervalMs=60000;
const id=x=>typeof x==='string'&&/^[0-9a-f-]{36}$/i.test(x);
const stamp=x=>Number.isSafeInteger(x)&&x>0;
const states=new Set(['OFF','CONNECTING','OPEN','RECONNECTING','DOWN']);
const lane=x=>states.has(x?.state)?{state:x.state,gaps:Number.isSafeInteger(x.gaps)?x.gaps:null,
  last_frame_ms:stamp(x.last_frame_ms)?x.last_frame_ms:null,heartbeats:Number.isSafeInteger(x.heartbeats)?x.heartbeats:null}:{state:'DOWN'};

export function summarize(rows,now){
 const window=rows.filter(x=>stamp(x?.at)&&id(x?.session)&&x.at<=now&&now-x.at<=90000000).slice(-maxSamples);
 const lanes={};
 for(const n of ['market','sports']){
  let open=0,bad=0,largest=0,boundaries=0,first=null,prior=null;
  for(const s of window){
   const x=s[n];
   if(x?.state==='OFF')continue;
   if(first===null)first=s.at;
   if(prior){
    largest=Math.max(largest,s.at-prior.at);
    if(s.session!==prior.session||x?.gaps!==prior[n]?.gaps)boundaries++;
   }
   if(s.cache_stale===false&&x?.state==='OPEN')open++;else bad++;
   prior=s;
  }
  const span=prior&&first!==null?prior.at-first:0;
  lanes[n]={open_samples:open,other_samples:bad,observed_span_seconds:Math.floor(span/1000),
   largest_sample_gap_seconds:Math.floor(largest/1000),observed_boundaries:boundaries,
   latest_sample_age_seconds:prior?Math.floor((now-prior.at)/1000):null,
   window_observed_24h:span>=86400000&&bad===0&&boundaries===0&&largest<=90000&&now-prior.at<=90000};
 }
 return {source:'POLYMARKET_PUBLIC_STREAM',coverage:'minute_samples_not_lossless_feed',samples:window.length,...lanes};
}

async function current(dir){
 const stat=await fs.lstat(dir);
 if(!stat.isDirectory()||stat.uid!==process.getuid()||(stat.mode&0o077)!==0)throw Error('UNSAFE_STREAM_DIRECTORY');
 const f=await fs.open(path.join(dir,file),constants.O_RDONLY|constants.O_NOFOLLOW|constants.O_NONBLOCK);
 try{
  const s=await f.stat();
  if(!s.isFile()||s.uid!==process.getuid()||(s.mode&0o077)!==0||s.size>1400000)throw Error('UNSAFE_STREAM_FILE');
  const d=JSON.parse(await f.readFile('utf8'));
  if(!Array.isArray(d?.rows)||d.rows.length>maxSamples)throw Error('STREAM_CONTINUITY_UNAVAILABLE');
  return d.rows;
 }finally{await f.close();}
}
export async function readContinuity(_=null,dir=defaultDir){
 try{return summarize(await current(dir),Date.now());}
 catch(e){if(e.code==='ENOENT')return summarize([],Date.now());throw e;}
}

async function supervise(){
 let rows;
 try{rows=await current(defaultDir);}catch(e){if(e.code==='ENOENT')rows=[];else throw e;}
 const worker=fileURLToPath(new URL('./public-stream.mjs',import.meta.url));
 const session=randomUUID();
 let child=null,retry=0,backoff=null,closing=false,busy=false;
 const start=()=>{
  if(closing)return;
  child=spawn(process.execPath,[worker,'collect'],{stdio:'ignore',env:{HOME:os.homedir(),PATH:'/usr/bin:/bin'}});
  const restart=()=>{
   child=null;if(closing||backoff)return;
   backoff=setTimeout(()=>{backoff=null;start();},Math.min(60000,1000*2**Math.min(retry++,6)));
  };
  child.once('error',restart);
  child.once('exit',restart);
 };
 const sample=async()=>{
  if(busy||closing)return;
  busy=true;
  const temp=path.join(defaultDir,'.continuity-'+randomUUID());
  try{
   const data=await streamRead('status',{}).catch(()=>null);
   const childActive=Boolean(child?.pid)&&child.exitCode===null&&child.signalCode===null;
   const healthy=childActive&&data?.cache_stale===false;
   if(healthy)retry=0;
   rows.push({at:Date.now(),session,cache_stale:!healthy,market:lane(data?.channels?.market),sports:lane(data?.channels?.sports)});
   rows=rows.slice(-maxSamples);
   await fs.writeFile(temp,JSON.stringify({rows}),{mode:0o600,flag:'wx'});
   await fs.rename(temp,path.join(defaultDir,file));
  }finally{await fs.unlink(temp).catch(()=>{});busy=false;}
 };
 const safelySample=()=>sample().catch(()=>{console.error('STREAM_CONTINUITY_WRITE_FAILED');});
 const timer=setInterval(safelySample,intervalMs);
 const begin=setTimeout(safelySample,12000);
 for(const sig of ['SIGINT','SIGTERM'])process.on(sig,()=>{
  closing=true;clearTimeout(begin);clearTimeout(backoff);clearInterval(timer);child?.kill('SIGTERM');
 });
 start();
}
if(process.argv[1]&&pathToFileURL(path.resolve(process.argv[1])).href===import.meta.url){
 if(process.argv.length!==2)process.exitCode=2;
 else try{await supervise();}catch{console.error('STREAM_SUPERVISOR_UNAVAILABLE');process.exitCode=2;}
}
