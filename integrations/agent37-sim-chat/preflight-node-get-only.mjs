// Upstream native preflight uses the pinned Python transport. Node has no
// approved authenticated fetch route. HTTP GET is not an effects guarantee.
globalThis.fetch=()=>{throw new Error('Denied: native preflight Node fetch disabled');};
