const originalFetch=globalThis.fetch;
const marketId=process.env.SIMMER_CHAT_CONTEXT_ID;
const uuid=/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
globalThis.fetch=(input,init={})=>{
 const u=new URL(input);
 if(!uuid.test(marketId??'')||u.origin!=='https://api.simmer.markets'||u.username||u.password||u.hash||
    u.pathname!=='/api/sdk/context/'+marketId||u.search!=='?venue=sim'||(init.method??'GET')!=='GET'||init.body!=null)
   throw new Error('Denied: only exact context SIM GET allowed; preflight Node fetch stays disabled');
 return originalFetch(input,{...init,redirect:'error'});
};
