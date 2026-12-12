// Dispatch capabilities only. Do not infer provider permission or persist a mode.
const profiles = Object.freeze({
  SIM: Object.freeze({
    mode:'SIM',
    bridge_dispatch:'EXISTING_SIM_ALLOWLIST',
    provider_write_available:false,
    provider_entitlements:'NOT_ATTESTED_BY_BRIDGE',
  }),
  LIVE: Object.freeze({
    mode:'LIVE',
    bridge_dispatch:'DISABLED',
    provider_write_available:false,
    provider_entitlements:'NOT_ATTESTED_BY_BRIDGE',
  }),
});

function fail(code) { throw Object.assign(new Error(code),{code}); }

function requireExplicitProfile(mode) {
  if(mode!=='SIM'&&mode!=='LIVE')fail('EXPLICIT_MODE_REQUIRED');
  return profiles[mode];
}

export function requireSimBridgeDispatch(mode) {
  const profile=requireExplicitProfile(mode);
  if(profile.mode!=='SIM')fail('LIVE_DISABLED');
}

export function discoverBridgeProfiles(input={}) {
  if(!input||Object.getPrototypeOf(input)!==Object.prototype||Object.keys(input).some(k=>k!=='mode'))
    fail('INVALID_ARGUMENTS');
  const modeSpecified=Object.hasOwn(input,'mode');
  return {
    selection:'EXPLICIT_PER_CALL',
    default_mode:null,
    persistent_selection:false,
    automatic_fallback:false,
    profiles:modeSpecified?[requireExplicitProfile(input.mode)]:Object.values(profiles),
  };
}
