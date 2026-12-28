import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,writeFile,rm,chmod} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {configOf,emptyDoc,acceptMarket,acceptSports,collect,streamRead,streamWatch,endpoints} from './public-stream.mjs';
const primary='1', cfg={tokens:['1','2'],game_ids:['123']};
const snapshot={event_type:'book',asset_id:primary,bids:[{price:'0.5000',size:'15'},{price:'0.49',size:'5'}],
 asks:[{price:'0.54',size:'7'},{price:'0.56',size:'9'}],timestamp:'1770000000000',hash:'snapshot'};
const at=1770000000025;
const change=(rows,t='1770000000030')=>({event_type:'price_change',timestamp:t,price_changes:rows});

test('selection restricts identifiers and deduplicates watchlists',()=>{
 assert.deepEqual(configOf({tokens:['2','1','2'],game_ids:['123','123']}),cfg);
 for(const x of [{...cfg,venue:'LIVE'},{tokens:['../root'],game_ids:[]},{tokens:[],game_ids:[123]}])
  assert.throws(()=>configOf(x),/INVALID_STREAM_CONFIG/);
});
test('book deltas require the current revision, canonicalize and ignore exact duplicates',()=>{
 const d=emptyDoc();
 acceptMarket(d,change([{asset_id:primary,price:'0.5',size:'0',side:'BUY'}]),cfg,at);
 assert.equal(d.books[primary],undefined);
 acceptMarket(d,snapshot,cfg,at);
 assert.deepEqual(d.books[primary].bids,{'0.5':'15','0.49':'5'});
 const c=change([{asset_id:primary,price:'0.50',size:'0',side:'BUY',hash:'same'},
  {asset_id:primary,price:'0.51',size:'9',side:'BUY',hash:'same'}]);
 acceptMarket(d,c,cfg,at+10);acceptMarket(d,c,cfg,at+10);
 assert.deepEqual(d.books[primary].bids,{'0.49':'5','0.51':'9'});
 assert.equal(d.history.length,2);
 d.channels.market.revision++;
 acceptMarket(d,change([{asset_id:primary,price:'0.51',size:'0',side:'BUY'}]),cfg,at+25);
 assert.equal(d.books[primary].bids['0.51'],'9');
 acceptMarket(d,snapshot,cfg,at+30); // known older than the last delta, even on a new revision
 assert.equal(d.books[primary].bids['0.51'],'9');
 assert.notEqual(d.books[primary].revision,d.channels.market.revision);
 acceptMarket(d,{...snapshot,timestamp:'1770000000040'},cfg,at+31);
 assert.equal(d.books[primary].revision,d.channels.market.revision);
 assert.equal(d.books[primary].bids['0.51'],undefined);
});
test('sports only persists explicitly selected game IDs, without raw provider fields',()=>{
 const d=emptyDoc();
 acceptSports(d,{gameId:124,status:'Live',score:'8-9'},cfg,at);
 acceptSports(d,{gameId:123,status:'Live',score:'0-1',raw:'omit-me',live:true},cfg,at);
 acceptSports(d,{gameId:123,status:'Live',score:'0-1',raw:'omit-me',live:true},cfg,at+5);
 assert.equal(Object.keys(d.games).length,1);assert.equal(d.games['123'].score,'0-1');
 assert.equal(d.history.length,1);assert.equal(JSON.stringify(d).includes('omit-me'),false);
});
test('stale checkpoint never returns fresh books, history is selector-scoped',async(t)=>{
 const dir=await mkdtemp(path.join(tmpdir(),'stream-recency-'));t.after(()=>rm(dir,{recursive:true,force:true}));
 const doc=emptyDoc();
 doc.channels.market.state='OPEN';doc.checkpoint_ms=at;doc.watchlist=cfg;
 acceptMarket(doc,snapshot,cfg,at);
 await writeFile(path.join(dir,'checkpoint.json'),JSON.stringify(doc),{mode:0o600});
 const fresh=await streamRead('snapshot',{token_id:'1',depth:1},dir,()=>at+100);
 assert.equal(fresh.fresh,true);assert.equal(fresh.executable_quotes,false);assert.equal(fresh.apparent_source_lag_ms,25);
 assert.deepEqual(fresh.book.bids,[{price:'0.5',size:'15'}]);
 const stale=await streamRead('snapshot',{token_id:'1'},dir,()=>at+10001);
 assert.equal(stale.fresh,false);assert.equal(stale.book_synchronized,false);
 assert.equal((await streamRead('history',{token_id:'2'},dir,()=>at)).rows.length,0);
 await assert.rejects(streamRead('snapshot',{token_id:'1',game_id:'123'},dir),/INVALID_ARGUMENTS/);
 await chmod(path.join(dir,'checkpoint.json'),0o640);
 await assert.rejects(streamRead('status',{},dir),/UNSAFE_STREAM_FILE/);
});
test('collector sends exact public subscription and sports pong; checkpoint on stop is not fresh',async(t)=>{
 const dir=await mkdtemp(path.join(tmpdir(),'stream-collector-'));t.after(()=>rm(dir,{recursive:true,force:true}));
 await writeFile(path.join(dir,'config.json'),JSON.stringify(cfg),{mode:0o600});
 const files=new Map();
 class Fake extends EventTarget{
  constructor(url){super();this.url=url;this.sent=[];files.set(url,this);}
  send(s){this.sent.push(s);}
  close(){}
  event(type,data){this.dispatchEvent(Object.assign(new Event(type),{data}));}
 }
 const close=await collect(dir,{getWebSocket:()=>Fake,now:()=>at});
 t.after(close);
 const m=files.get(endpoints.market),s=files.get(endpoints.sports);
 m.event('open');s.event('open');
 assert.deepEqual(JSON.parse(m.sent[0]),{type:'market',assets_ids:['1','2'],custom_feature_enabled:true});
 s.event('message','ping');
 assert.deepEqual(s.sent,['pong']);
 s.event('message',JSON.stringify({gameId:124,status:'Live',score:'12-10'}));
 m.event('message',JSON.stringify(snapshot));
 await close();
 const got=await streamRead('status',{},dir,()=>at);
 assert.equal(got.channels.market.state,'OFF');assert.equal(got.channels.sports.heartbeats,1);
 assert.equal(got.channels.market.connection_opened_ms,at);assert.equal(got.channels.market.connection_handshake_ms,0);
 assert.equal(got.channels.market.gaps,1);assert.equal(got.channels.market.last_gap_ms,at);
 assert.equal(got.channels.sports.last_valid_data_ms,at);
 assert.equal((await streamRead('snapshot',{token_id:'1'},dir,()=>at)).fresh,false);
});

test('watchlist replacement is local and atomic and does not accept an outbound target',async(t)=>{
 const dir=await mkdtemp(path.join(tmpdir(),'stream-watch-'));t.after(()=>rm(dir,{recursive:true,force:true}));
 const got=await streamWatch({tokens:['2','1','2'],game_ids:['123']},dir);
 assert.deepEqual(got.desired,cfg);assert.equal(got.state,'WATCHLIST_SAVED_AWAITING_COLLECTOR');
 await assert.rejects(streamWatch({...cfg,url:'wss://unrelated.invalid'},dir),/INVALID_STREAM_CONFIG/);
 const got2=await streamWatch({tokens:['1'],game_ids:[]},dir);
 assert.deepEqual(got2.desired,{tokens:['1'],game_ids:[]});
});
test('lifecycle events must contain a watched asset and do not leak unrelated identifiers',()=>{
 const d=emptyDoc(),market='0x'+'b'.repeat(64),e={event_type:'market_resolved',assets_ids:['1','555'],market,
  winning_asset_id:'555',winning_outcome:'No',timestamp:'1770000000025',unrelated:'redact'};
 acceptMarket(d,e,cfg,at);acceptMarket(d,e,cfg,at);
 acceptMarket(d,{...e,assets_ids:['555']},cfg,at);
 assert.deepEqual(d.history,[{type:'market_resolved',token_id:'1',condition_id:market,source_ms:at,watched_outcome_won:false,winning_outcome:'No',at_ms:at}]);
});

test('sports health separates legitimate slug-only and other-game frames from invalid frames',()=>{
 const d=emptyDoc(),c=d.channels.sports;
 assert.equal(acceptSports(d,{slug:'nba-test-2026-12-12',leagueAbbreviation:'NBA',live:true,ended:false,score:'1-0'},cfg,at),true);
 assert.equal(acceptSports(d,{gameId:124,status:'Live',score:'8-9'},cfg,at+1),true);
 assert.equal(acceptSports(d,{gameId:123,slug:'nba-test-2026-12-12',leagueAbbreviation:'NBA',live:true,ended:false},cfg,at+2),false);
 assert.equal(acceptSports(d,{slug:'just-no-match'},cfg,at+3),false);
 assert.equal(c.invalid_frames,2);assert.equal(c.outside_watchlist_frames,2);
 assert.equal(c.last_valid_data_ms,at+1);
 assert.equal(Object.keys(d.games).length,0);assert.equal(d.history.length,0);
 assert.equal(acceptSports(d,{gameId:123,status:'Live',score:'0-1'},cfg,at+4),true);
 assert.equal(d.games['123'].score,'0-1');assert.equal(c.last_valid_data_ms,at+4);
});
test('market last_valid_data_ms tracks only accepted scoped frames, not malformed or older data',()=>{
 const d=emptyDoc(),c=d.channels.market;
 acceptMarket(d,{...snapshot,asset_id:'555'},cfg,at);
 acceptMarket(d,{...snapshot,bids:[{price:'bad',size:'15'}]},cfg,at+1);
 acceptMarket(d,'PONG',cfg,at+2);
 assert.equal(c.last_valid_data_ms,null);
 acceptMarket(d,snapshot,cfg,at+3);
 assert.equal(c.last_valid_data_ms,at+3);
 acceptMarket(d,{...snapshot,timestamp:'1769999999999'},cfg,at+4);
 assert.equal(c.last_valid_data_ms,at+3);
 acceptMarket(d,change([{asset_id:primary,price:'0.50',size:'18',side:'BUY'}]),cfg,at+5);
 assert.equal(c.last_valid_data_ms,at+5);
});

test('Sports lifecycle metadataGameId is not substituted for the watched gameId',()=>{
 const d=emptyDoc(),c=d.channels.sports;
 const legitimate={metadataGameId:'123',leagueAbbreviation:'NBA',live:true,ended:false,period:'Q1',score:'2-1'};
 assert.equal(acceptSports(d,legitimate,cfg,at),true);
 assert.equal(acceptSports(d,{...legitimate,metadataGameId:'not a valid id'},cfg,at+1),false);
 assert.equal(c.outside_watchlist_frames,1);assert.equal(c.invalid_frames,1);
 assert.deepEqual(Object.keys(d.games),[]);assert.equal(d.history.length,0);
});
