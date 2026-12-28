import {constants} from 'node:fs';
import {open,lstat,writeFile,rename,unlink} from 'node:fs/promises';
import {createHash,randomUUID} from 'node:crypto';
import path from 'node:path';
import os from 'node:os';
import {fileURLToPath,pathToFileURL} from 'node:url';

export const endpoints=Object.freeze({
 market:'wss://ws-subscriptions-clob.polymarket.com/ws/market',
 sports:'wss://sports-api.polymarket.com/ws'
});
// The name predates the removal of the chat bridge: kept, so that an existing cache is still found.
export const defaultDir=path.join(os.homedir(),'.simmer-chat-readonly','public-stream-v1');
const maxTokens=20,maxGames=20,maxLevels=1000,maxHistory=240,maxFrame=2_000_000;
const maxFile=8_000_000;
export const maxSameTimestampObservations=256;
const clockKey=Symbol('book-replay-window');

const token=x=>typeof x==='string'&&/^[1-9][0-9]{0,77}$/.test(x);
const gid=x=>typeof x==='string'&&/^[1-9][0-9]{0,14}$/.test(x);
const condition=x=>typeof x==='string'&&/^0x[0-9a-f]{64}$/i.test(x);
const text=(x,n)=>typeof x==='string'&&x.length<=n&&!/[\x00-\x1f\x7f]/u.test(x)?x:null;
const dec=x=>typeof x==='string'&&/^\d{1,20}(?:\.\d{1,24})?$/.test(x);
const decimalKey=x=>{const [w,f='']=x.split('.');const rem=f.replace(/0+$/,'');return w.replace(/^0+(?=\d)/,'')+(rem?'.'+rem:'');};
const price=x=>dec(x)&&/^(?:0(?:\.\d+)?|1)$/.test(decimalKey(x));
const bool=x=>typeof x==='boolean'?x:null;
const ms=x=>(typeof x==='string'&&/^\d{13}$/.test(x)||Number.isSafeInteger(x)&&x>=1000000000000&&x<=9999999999999)?Number(x):null;
const stamp=()=>Date.now();
const emptyChannel=()=>({state:'OFF',started_ms:null,connection_opened_ms:null,connection_handshake_ms:null,last_frame_ms:null,last_valid_data_ms:null,last_pong_ms:null,heartbeats:0,connections:0,gaps:0,last_gap_ms:null,invalid_frames:0,book_anomalies:0,outside_watchlist_frames:0,last_error:null,revision:0});
const emptyDoc=()=>({schema:1,source:'POLYMARKET_PUBLIC_STREAM',scope:'PUBLIC_REFERENCE',executable_quotes:false,started_ms:stamp(),checkpoint_ms:null,channels:{market:emptyChannel(),sports:emptyChannel()},books:Object.create(null),book_watermarks:Object.create(null),games:Object.create(null),history:[]});

export function configOf(x){
 if(!x||Object.getPrototypeOf(x)!==Object.prototype||Object.keys(x).sort().join(',')!=='game_ids,tokens'||
    !Array.isArray(x.tokens)||x.tokens.length>maxTokens||x.tokens.some(t=>!token(t))||
    !Array.isArray(x.game_ids)||x.game_ids.length>maxGames||x.game_ids.some(t=>!gid(t)))
  throw Error('INVALID_STREAM_CONFIG');
 return {tokens:[...new Set(x.tokens)].sort(),game_ids:[...new Set(x.game_ids)].sort()};
}

async function ownDir(dir){
 const s=await lstat(dir);
 if(!s.isDirectory()||s.uid!==process.getuid()||(s.mode&0o077)!==0)throw Error('UNSAFE_STREAM_DIRECTORY');
}
async function privateJson(fname){
 const fh=await open(fname,constants.O_RDONLY|constants.O_NOFOLLOW|constants.O_NONBLOCK);
 try{
  const s=await fh.stat();
  if(!s.isFile()||s.uid!==process.getuid()||(s.mode&0o077)!==0||s.size>maxFile)throw Error('UNSAFE_STREAM_FILE');
  return JSON.parse(await fh.readFile('utf8'));
 }finally{await fh.close();}
}
async function atomicJson(dir,name,obj){
 const target=path.join(dir,name);
 const temporary=path.join(dir,'.stream-'+randomUUID());
 const bytes=JSON.stringify(obj);
 if(Buffer.byteLength(bytes)>maxFile)throw Error('STREAM_CACHE_LIMIT');
 try{await writeFile(temporary,bytes,{mode:0o600,flag:'wx'});await rename(temporary,target);}
 finally{await unlink(temporary).catch(()=>{});}
}

export async function streamWatch(args,dir=defaultDir){
 const desired=configOf(args);
 await ownDir(dir);
 await atomicJson(dir,'config.json',desired);
 return {source:'POLYMARKET_PUBLIC_STREAM',scope:'PUBLIC_REFERENCE',executable_quotes:false,
  state:'WATCHLIST_SAVED_AWAITING_COLLECTOR',desired};
}
const watched=(cfg,id)=>cfg.tokens.includes(id);
function levels(rows){
 if(!Array.isArray(rows)||rows.length>maxLevels)return null;
 const map=new Map();
 for(const r of rows){
  if(!price(r?.price)||!dec(r.size))return null;
  if(decimalKey(r.size)!=='0')map.set(decimalKey(r.price),decimalKey(r.size));
 }
 return map;
}
const books=(doc,id)=>doc.books[id];
const validSync=(doc,id)=>books(doc,id)?.synced===true&&books(doc,id).revision===doc.channels.market.revision;
const sort=(m,sign)=>Object.entries(m).sort((a,b)=>sign*(a[0]<b[0]?-1:a[0]>b[0]?1:0));
const quote=(b)=>{
 const bid=sort(b.bids,-1)[0]?.[0]??null,ask=sort(b.asks,1)[0]?.[0]??null;
 return {bid,ask};
};
function append(doc,row){
 doc.history.push(row);while(doc.history.length>maxHistory)doc.history.shift();
}
const marketData=(doc,now)=>{doc.channels.market.last_valid_data_ms=now;};
// Timestamps are not sequence numbers. Keep only the newest observed timestamp,
// scoped to this token and connection, and never persist replay fingerprints.
const newerWindow=timestamp=>({timestamp,observations:new Set(),hadDelta:false});
function advanceBookWatermark(doc,id,timestamp){
 const prev=doc.book_watermarks[id]??null;
 if(timestamp!==null&&(prev===null||timestamp>prev))doc.book_watermarks[id]=timestamp;
}
function digestBook(bids,asks){
 return createHash('sha256').update(JSON.stringify([sort(bids,-1),sort(asks,1)])).digest('hex');
}
function taint(doc,b,reason,now){
 if(!b||b.tainted)return false;
 b.synced=false;
 b.tainted=reason;
 doc.channels.market.book_anomalies++;
 doc.channels.market.last_book_anomaly_ms=now;
 return true;
}
function bookEvent(doc,e,cfg,now){
 const id=e?.asset_id;
 if(!token(id)||!watched(cfg,id))return false;
 const prev=books(doc,id);
 const sameConnection=prev?.revision===doc.channels.market.revision;
 const incoming=ms(e.timestamp);
 const lastSeen=doc.book_watermarks[id]??null;
 if(incoming!==null&&lastSeen!==null&&incoming<lastSeen)return false;
 if(sameConnection&&prev.tainted&&(incoming===null||incoming===lastSeen))return false;
 const b=levels(e.bids),a=levels(e.asks);
 if(!b||!a||incoming===null){
  doc.channels.market.invalid_frames++;
  return sameConnection?taint(doc,prev,'INVALID_BOOK_SNAPSHOT',now):false;
 }
 const current=incoming===lastSeen&&sameConnection;
 const bids=Object.fromEntries(b),asks=Object.fromEntries(a);
 const sig='book:'+digestBook(bids,asks);
 const prevWindow=current?prev[clockKey]:null;
 const window=prevWindow??newerWindow(incoming);
 if(current){
  const sameLevels=sig==='book:'+digestBook(prev.bids,prev.asks);
  if(!sameLevels&&(window.observations.has(sig)||window.hadDelta))
   return taint(doc,prev,'AMBIGUOUS_SAME_TIMESTAMP_SNAPSHOT',now);
  if(!window.observations.has(sig)&&window.observations.size>=maxSameTimestampObservations)
   return taint(doc,prev,'BOOK_REPLAY_WINDOW_EXHAUSTED',now);
  if(sameLevels&&prev.synced){
   window.observations.add(sig);
   prev[clockKey]=window;
   advanceBookWatermark(doc,id,incoming);
   marketData(doc,now);return false;
  }
 }
 window.observations.add(sig);
 const entry={revision:doc.channels.market.revision,synced:true,bids,asks,[clockKey]:window,tainted:null,
  hash:text(e.hash,128),source_ms:incoming,received_ms:now,last_trade:null,tick_size:price(e.tick_size)?e.tick_size:null};
 doc.books[id]=entry;
 advanceBookWatermark(doc,id,incoming);
 marketData(doc,now);
 append(doc,{type:'book_snapshot',token_id:id,at_ms:now,source_ms:incoming,...quote(entry)});
 return false;
}
function changeEvent(doc,e,cfg,now){
 if(!Array.isArray(e.price_changes)||e.price_changes.length>maxLevels){doc.channels.market.invalid_frames++;return false;}
 const incoming=ms(e.timestamp),changed=new Map();
 let anomaly=false;
 for(const c of e.price_changes){
  const id=c?.asset_id;
  if(!token(id)||!watched(cfg,id)||!validSync(doc,id))continue;
  const b=books(doc,id);
  const lastSeen=doc.book_watermarks[id]??null;
  if(incoming!==null&&lastSeen!==null&&incoming<lastSeen)continue;
  if(incoming===null||!['BUY','SELL'].includes(c.side)||!price(c.price)||!dec(c.size)){
   doc.channels.market.invalid_frames++;
   anomaly=taint(doc,b,'INVALID_BOOK_DELTA',now)||anomaly;
   continue;
  }
  if(incoming!==lastSeen||!b[clockKey])b[clockKey]=newerWindow(incoming);
  const window=b[clockKey];
  const side=c.side==='BUY'?b.bids:b.asks,hash=text(c.hash,128);
  const px=decimalKey(c.price),size=decimalKey(c.size),before=side[px]??'0';
  // The documented hash is opaque, not a cursor. Normalize the semantic
  // level write so that equal same-ms payloads remain identifiable.
  const key=c.side+':'+px+':'+size;
  if(window.observations.has(key)){
   if(before!==size)anomaly=taint(doc,b,'AMBIGUOUS_SAME_TIMESTAMP_REPLAY',now)||anomaly;
   else marketData(doc,now);
   continue;
  }
  if(window.observations.size>=maxSameTimestampObservations){
   anomaly=taint(doc,b,'BOOK_REPLAY_WINDOW_EXHAUSTED',now)||anomaly;
   continue;
  }
  window.observations.add(key);
  window.hadDelta=true;
  if(before===size){advanceBookWatermark(doc,id,incoming);marketData(doc,now);continue;}
  if(size!=='0'&&before==='0'&&Object.keys(side).length>=maxLevels){
   anomaly=taint(doc,b,'BOOK_LEVEL_LIMIT',now)||anomaly;
   continue;
  }
  if(size==='0')delete side[px];else side[px]=size;
  advanceBookWatermark(doc,id,incoming);
  marketData(doc,now);
  b.hash=hash;b.source_ms=incoming;b.received_ms=now;
  changed.set(id,b);
 }
 for(const [id,b] of changed)if(b.synced)append(doc,{type:'book_change',token_id:id,at_ms:now,source_ms:incoming,...quote(b)});
 return anomaly;
}
function lifecycle(doc,e,cfg,now){
 if(!condition(e?.market)||!Array.isArray(e.assets_ids)||e.assets_ids.length>maxTokens||
      !e.assets_ids.every(token))return;
 for(const id of new Set(e.assets_ids)){
  if(!watched(cfg,id))continue;
  marketData(doc,now);
  const source_ms=ms(e.timestamp);
  const marker={type:e.event_type,token_id:id,condition_id:e.market.toLowerCase(),source_ms};
  if(e.event_type==='new_market'){
   marker.title=text(e.question,300);marker.slug=text(e.slug,160);
  }else{
   marker.watched_outcome_won=token(e.winning_asset_id)?e.winning_asset_id===id:null;
   marker.winning_outcome=text(e.winning_outcome,80);
  }
  if(doc.history.some(x=>x.type===marker.type&&x.token_id===id&&x.condition_id===marker.condition_id&&x.source_ms===source_ms))continue;
  append(doc,{...marker,at_ms:now});
 }
}
export function acceptMarket(doc,data,cfg,now=stamp()){
 const source=Array.isArray(data)?data:[data];
 if(source.length>maxLevels){doc.channels.market.invalid_frames++;return false;}
 let anomaly=false;
 for(const e of source){
  if(e?.event_type==='book'){anomaly=bookEvent(doc,e,cfg,now)||anomaly;continue;}
  if(e?.event_type==='price_change'){anomaly=changeEvent(doc,e,cfg,now)||anomaly;continue;}
  if(e?.event_type==='new_market'||e?.event_type==='market_resolved'){lifecycle(doc,e,cfg,now);continue;}
  const id=e?.asset_id;
  if(!token(id)||!watched(cfg,id)||!validSync(doc,id))continue;
  const b=books(doc,id);
  if(e.event_type==='last_trade_price'&&price(e.price)&&dec(e.size)){
   marketData(doc,now);
   const last={price:e.price,size:e.size,side:['BUY','SELL'].includes(e.side)?e.side:null,source_ms:ms(e.timestamp)};
   if(JSON.stringify(last)===JSON.stringify(b.last_trade))continue;
   b.last_trade=last;
   append(doc,{type:'last_trade',token_id:id,at_ms:now,...last});
  }
  if(e.event_type==='tick_size_change'&&price(e.new_tick_size)){b.tick_size=e.new_tick_size;marketData(doc,now);}
  if(e.event_type==='best_bid_ask'&&price(e.best_bid)&&price(e.best_ask)){
   marketData(doc,now);
   const top={bid:decimalKey(e.best_bid),ask:decimalKey(e.best_ask),spread:price(e.spread)?decimalKey(e.spread):null,source_ms:ms(e.timestamp)};
   if(JSON.stringify(top)!==JSON.stringify(b.provider_top)){b.provider_top=top;append(doc,{type:'provider_top',token_id:id,at_ms:now,...top});}
  }
 }
 return anomaly;
}
// The wire also emits slug-only lifecycle records, not safely joinable to a watched game ID.
const sportsSlug=x=>typeof x==='string'&&x.length<=160&&/^[a-z0-9]+(?:-[a-z0-9]+)+$/i.test(x);
export function acceptSports(doc,data,cfg,now=stamp()){
 const x=data?.topic==='sports'?data.payload:data;
 const id=typeof x?.gameId==='number'&&Number.isSafeInteger(x.gameId)?String(x.gameId):x?.gameId;
 const channel=doc.channels.sports;
 const identified=gid(id)&&typeof x.status==='string'&&x.status.trim().length>0&&text(x.status,64)!==null;
 const metadataId=typeof x?.metadataGameId==='number'&&Number.isSafeInteger(x.metadataGameId)?
   String(x.metadataGameId):x?.metadataGameId;
 const hasMetadataId=typeof metadataId==='string'&&/^[a-zA-Z0-9][a-zA-Z0-9._:-]{0,127}$/.test(metadataId);
 const lifecycleWithoutGameId=x?.gameId==null&&(sportsSlug(x?.slug)||hasMetadataId)&&
   typeof x.live==='boolean'&&typeof x.ended==='boolean'&&typeof x.leagueAbbreviation==='string'&&
   x.leagueAbbreviation.trim().length>0&&text(x.leagueAbbreviation,30)!==null;
 if(!identified&&!lifecycleWithoutGameId){channel.invalid_frames++;return false;}
 channel.last_valid_data_ms=now;
 if(!identified||!cfg.game_ids.includes(id)){channel.outside_watchlist_frames++;return true;}
 const row={game_id:id,status:text(x.status,64),score:text(x.score,64),period:text(x.period,64),elapsed:text(x.elapsed,64),
  live:bool(x.live),ended:bool(x.ended),home_team:text(x.homeTeam,100),away_team:text(x.awayTeam,100),
  league:text(x.leagueAbbreviation,30)};
 if(row.status===null)return;
 const previous=doc.games[id];
 doc.games[id]={...row,revision:doc.channels.sports.revision,received_ms:now};
 if(!previous||Object.keys(row).some(k=>row[k]!==previous[k]))
  append(doc,{type:'sports_update',at_ms:now,...row});
 return true;
}
export {emptyDoc};

function makeLane(name,{doc,getConfig,active,onAnomaly,getWebSocket=()=>WebSocket,now=stamp}){
 const c=doc.channels[name];
 let ws=null,timeout=null,heartbeat=null,retry=0,generation=0,ended=false;
 function clear(){clearTimeout(timeout);clearInterval(heartbeat);timeout=heartbeat=null;}
 function reset(){
  ++generation;clear();
  try{ws?.close();}catch{}ws=null;
  c.state='OFF';c.revision++;
 }
 function retryLater(tag,opened){
  reset();
  c.last_error=tag;
  if(opened){c.gaps++;c.last_gap_ms=now();}
  if(ended||!active())return;
  c.state='RECONNECTING';
  timeout=setTimeout(connect,Math.min(60000,1000*2**Math.min(retry++,6)));
 }
 function connect(){
  if(ended||!active())return;
  const g=++generation;
  c.state='CONNECTING';c.started_ms=now();c.connection_opened_ms=null;c.connection_handshake_ms=null;c.last_frame_ms=null;c.last_valid_data_ms=null;c.last_pong_ms=null;
  let opened=false;
  try{const WS=getWebSocket();ws=new WS(endpoints[name]);}
  catch{retryLater('CONNECT_FAILED',opened);return;}
  timeout=setTimeout(()=>{if(g===generation)retryLater('CONNECT_TIMEOUT',opened);},15000);
  ws.addEventListener('open',()=>{
   if(g!==generation)return;
   clearTimeout(timeout);timeout=null;
   c.state='OPEN';c.connection_opened_ms=now();c.connection_handshake_ms=Math.max(0,c.connection_opened_ms-c.started_ms);c.connections++;c.last_error=null;c.revision++;opened=true;
   const socket=ws;
   if(name==='market'){
    try{socket.send(JSON.stringify({type:'market',assets_ids:getConfig().tokens,custom_feature_enabled:true}));}
    catch{retryLater('SUBSCRIBE_FAILED',opened);return;}
   }
   heartbeat=setInterval(()=>{
    if(g!==generation)return;
    const last=name==='market'?(c.last_pong_ms??c.started_ms):Math.max(c.last_pong_ms??0,c.last_valid_data_ms??0,c.started_ms);
    const since=now()-last;
    if(since>(name==='market'?26000:17000)){retryLater('HEARTBEAT_TIMEOUT',opened);return;}
    if(name==='market'){try{socket.send('PING');}catch{retryLater('HEARTBEAT_SEND_FAILED',opened);}}
   },name==='market'?10000:5000);
  });
  ws.addEventListener('message',e=>{
   if(g!==generation||!opened)return;
   const body=e.data;
   if(typeof body!=='string'||body.length>maxFrame){c.invalid_frames++;return;}
   c.last_frame_ms=now();
   if(name==='market'&&body==='PONG'||name==='sports'&&body==='ping'){
    c.last_pong_ms=now();c.heartbeats++;retry=0;
    if(name==='sports'){try{ws.send('pong');}catch{retryLater('HEARTBEAT_SEND_FAILED',opened);}}
    return;
   }
   try{
    const j=JSON.parse(body);
    if(name==='market'){
     if(acceptMarket(doc,j,getConfig(),now())){
      retryLater('BOOK_RESYNC_REQUIRED',opened);
      onAnomaly?.();
     }
    }
    else if(acceptSports(doc,j,getConfig(),now()))retry=0;
   }catch{c.invalid_frames++;}
  });
  ws.addEventListener('close',()=>{if(g===generation)retryLater('CONNECTION_CLOSED',opened);});
  ws.addEventListener('error',()=>{if(g===generation)retryLater('CONNECTION_ERROR',opened);});
 }
 return {restart(){const open=c.state==='OPEN';reset();if(open){c.gaps++;c.last_gap_ms=now();}retry=0;connect();},
  stop(){const wasOpen=c.state==='OPEN';ended=true;reset();if(wasOpen){c.gaps++;c.last_gap_ms=now();}}};
}

export async function collect(dir=defaultDir,{getWebSocket,now=stamp}={}){
 await ownDir(dir);
 let cfg,doc=emptyDoc(),timer,lanes,busy=false,closed=false;
 try{
  cfg=configOf(await privateJson(path.join(dir,'config.json')));
  try{
   const previous=await privateJson(path.join(dir,'checkpoint.json'));
   if(previous?.schema===1&&previous?.source===doc.source&&Array.isArray(previous.history)){
    doc.history=previous.history.slice(-maxHistory);
    const saved=previous.book_watermarks;
    if(saved!==undefined&&(saved===null||typeof saved!=='object'||Array.isArray(saved)||
       Object.keys(saved).length>maxTokens))throw Error('INVALID_BOOK_WATERMARKS');
    for(const id of cfg.tokens){
     // Old checkpoint versions can provide only the cached book timestamp.
     const explicit=saved!==undefined&&Object.hasOwn(saved,id);
     const known=ms(explicit?saved[id]:previous.books?.[id]?.source_ms);
     if(explicit&&known===null)throw Error('INVALID_BOOK_WATERMARKS');
     if(known!==null)advanceBookWatermark(doc,id,known);
    }
    for(const n of Object.keys(endpoints)){
     const prior=previous.channels?.[n];
     if(prior&&Number.isSafeInteger(prior.revision)&&Number.isSafeInteger(prior.gaps)){
      doc.channels[n].revision=prior.revision+1;
      doc.channels[n].gaps=prior.gaps+(prior.state==='OPEN'?1:0);
     }
    }
   }
  }catch(e){if(e.code!=='ENOENT')throw e;}
  const laneCfg=()=>cfg;
  let pendingWrite=Promise.resolve();
  const flush=()=>{
   const commit=async()=>{
    doc.checkpoint_ms=now();
    doc.watchlist={tokens:cfg.tokens,game_ids:cfg.game_ids};
    await atomicJson(dir,'checkpoint.json',doc);
   };
   const write=pendingWrite.then(commit);
   pendingWrite=write.catch(()=>{});
   return write;
  };
  const onAnomaly=()=>{void flush().catch(()=>{doc.checkpoint_error='CHECKPOINT_WRITE_FAILED';});};
  lanes={market:makeLane('market',{doc,getConfig:laneCfg,active:()=>cfg.tokens.length>0,onAnomaly,getWebSocket,now}),
   sports:makeLane('sports',{doc,getConfig:laneCfg,active:()=>cfg.game_ids.length>0,getWebSocket,now})};
  await flush();
  lanes.market.restart();lanes.sports.restart();
  timer=setInterval(async()=>{
   if(busy||closed)return;
   busy=true;
   try{
    const next=configOf(await privateJson(path.join(dir,'config.json')));
    doc.config_error=null;
    const changedMarket=JSON.stringify(next.tokens)!==JSON.stringify(cfg.tokens);
    const changedSports=JSON.stringify(next.game_ids)!==JSON.stringify(cfg.game_ids);
    cfg=next;
    for(const id of Object.keys(doc.books))if(!cfg.tokens.includes(id))delete doc.books[id];
    for(const id of Object.keys(doc.book_watermarks))if(!cfg.tokens.includes(id))delete doc.book_watermarks[id];
    for(const id of Object.keys(doc.games))if(!cfg.game_ids.includes(id))delete doc.games[id];
    if(changedMarket)lanes.market.restart();
    if(changedSports)lanes.sports.restart();
   }catch{doc.config_error='INVALID_OR_UNAVAILABLE_CONFIG';}
   try{await flush();}catch{doc.checkpoint_error='CHECKPOINT_WRITE_FAILED';}
   finally{busy=false;}
  },3000);
  return async()=>{
   if(closed)return;
   closed=true;clearInterval(timer);
   lanes.market.stop();lanes.sports.stop();
   while(busy)await new Promise(r=>setTimeout(r,25));
   await flush();
  };
 }catch(e){clearInterval(timer);lanes?.market.stop();lanes?.sports.stop();throw e;}
}

function depthOf(l,sign,depth){return sort(l,sign).slice(0,depth).map(([price,size])=>({price,size}));}
export async function streamRead(op,args={},dir=defaultDir,now=stamp){
 if(!args||Object.getPrototypeOf(args)!==Object.prototype)throw Error('INVALID_ARGUMENTS');
 if(op==='status'){
  if(Object.keys(args).length)throw Error('INVALID_ARGUMENTS');
 }else if(op==='snapshot'||op==='history'){
  if(Object.keys(args).some(k=>!['token_id','game_id',op==='snapshot'?'depth':'limit'].includes(k))||
       Object.hasOwn(args,'token_id')===Object.hasOwn(args,'game_id')||
       (Object.hasOwn(args,'token_id')?!token(args.token_id):!gid(args.game_id)))throw Error('INVALID_ARGUMENTS');
 }else throw Error('INVALID_ARGUMENTS');
 const depth=args.depth??25,limit=args.limit??30;
 if(!Number.isSafeInteger(depth)||depth<1||depth>100||!Number.isSafeInteger(limit)||limit<1||limit>100)throw Error('INVALID_ARGUMENTS');
 await ownDir(dir);
 const d=await privateJson(path.join(dir,'checkpoint.json'));
 if(d?.schema!==1||d.source!=='POLYMARKET_PUBLIC_STREAM'||!Number.isSafeInteger(d.checkpoint_ms))throw Error('STREAM_NOT_READY');
 const age=now()-d.checkpoint_ms,cacheStale=age>10000||age<0;
 const base={source:d.source,scope:'PUBLIC_REFERENCE',executable_quotes:false,cache_stale:cacheStale,checkpoint_ms:d.checkpoint_ms};
 if(op==='status')return {...base,started_ms:d.started_ms,watchlist:d.watchlist,channels:d.channels,config_error:d.config_error??null,
  history_entries:d.history.length};
 const useToken=Object.hasOwn(args,'token_id'),id=useToken?args.token_id:args.game_id;
 if(op==='history')return {...base,rows:d.history.filter(r=>useToken?r.token_id===id:r.game_id===id).slice(-limit),bounded:true,may_have_gaps:true};
 const row=useToken?d.books[id]:d.games[id];
 const ch=d.channels[useToken?'market':'sports'];
 const current=!!row&&!cacheStale&&ch.state==='OPEN'&&row.revision===ch.revision&&(!useToken||row.synced);
 if(!row)return {...base,found:false,fresh:false};
 const msgAge=now()-row.received_ms,fresh=Boolean(current&&msgAge>=0&&msgAge<=30000);
 if(!useToken)return {...base,found:true,fresh,age_ms:msgAge,game:row};
 if(row.tainted)return {...base,found:true,fresh:false,book_synchronized:false,book_taint_reason:row.tainted,
  age_ms:msgAge,received_ms:row.received_ms,source_ms:row.source_ms};
 const latency=row.source_ms===null?null:row.received_ms-row.source_ms;
 return {...base,found:true,fresh,book_synchronized:current,book_taint_reason:row.tainted??null,age_ms:msgAge,received_ms:row.received_ms,source_ms:row.source_ms,
  apparent_source_lag_ms:latency,book:{...quote(row),bid_levels:d.books[id].bids?Object.keys(row.bids).length:0,
   ask_levels:Object.keys(row.asks).length,bids:depthOf(row.bids,-1,depth),asks:depthOf(row.asks,1,depth),
   last_trade:row.last_trade,tick_size:row.tick_size,provider_top:row.provider_top??null}};
}
if(process.argv[1]&&pathToFileURL(path.resolve(process.argv[1])).href===import.meta.url){
 try{
  const [cmd,arg,extra]=process.argv.slice(2);
  if(cmd==='collect'&&arg===undefined&&extra===undefined){
   const close=await collect();
   let closing=false;
   for(const sig of ['SIGINT','SIGTERM'])process.on(sig,()=>{if(!closing){closing=true;close().catch(()=>{process.exitCode=2;});}});
  }else if(['status','snapshot','history'].includes(cmd)&&!extra)
   console.log(JSON.stringify(await streamRead(cmd,arg?JSON.parse(arg):{})));
  else throw Error('INVALID_ARGUMENTS');
 }catch(e){console.error(JSON.stringify({ok:false,error:e?.message==='INVALID_ARGUMENTS'?'INVALID_ARGUMENTS':'STREAM_NOT_READY'}));process.exitCode=2;}
}
