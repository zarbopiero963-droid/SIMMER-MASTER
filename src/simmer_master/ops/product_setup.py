"""Portable, private preflight and explicit foreground launch of read-only MCP.

No installer, login enrolment, public ingress, provider dispatch other than
the existing authenticated GET-only resources, wallet action, or write route.
Plan/check never contacts the issuer/provider or starts a listener.
"""
from __future__ import annotations

import argparse
import asyncio
from dataclasses import dataclass, field
import importlib.metadata
from hmac import compare_digest
import json
import os
from pathlib import Path
import platform
import re
import shutil
import socket
import stat
import sys
from urllib.parse import urlsplit
from types import SimpleNamespace

import uvicorn

from ..financial_policy import FinancialBoundaryError, require_sim_process
from ..mcp import toronto_http, toronto_account_http, toronto_unified_http
from ..multiprovider.sx_toronto_runtime import load_read_env
from . import profile_setup

CATALOG = "TORONTO_CATALOG_READ"
ACCOUNT = "TORONTO_ACCOUNT_READ"
UNIFIED = "TORONTO_UNIFIED_READ"
CONFIG_FILE = "setup.json"
SECRET_FILE = "introspection-secret"
RECEIPT_FILE = "offline-install.json"
_FIELDS = frozenset({"schema","profile","port","resource","issuer","introspection_url",
                     "introspection_client_id","subject","discovery","read_env_path","artifact_sha256"})
_SHA = re.compile(r"[a-f0-9]{64}\Z")
_WHEEL = re.compile(r"simmer_master-[A-Za-z0-9_.+-]+\.whl\Z")


class SetupError(ValueError):
    """Fixed diagnostic codes only; no paths, URLs, credentials or user values."""


def _unique(items):
    result=dict(items)
    if len(result)!=len(items): raise SetupError("CONFIG_DUPLICATE_KEY")
    return result


def _json(raw):
    try:
        value=json.loads(raw,object_pairs_hook=_unique,parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
    except SetupError:
        raise
    except (ValueError,TypeError,UnicodeError,RecursionError):
        raise SetupError("CONFIG_PARSE") from None
    if type(value) is not dict: raise SetupError("CONFIG_SCHEMA")
    return value


def _directory(path):
    if sys.platform!="linux": raise SetupError("HOST_NOT_LINUX")
    if type(path) not in (str,Path) and not isinstance(path,Path): raise SetupError("PATH_INVALID")
    p=Path(path)
    if not p.is_absolute() or p.root!="/" or ".." in p.parts or len(p.parts)<2:
        raise SetupError("PATH_INVALID")
    flags=os.O_DIRECTORY|os.O_NOFOLLOW|os.O_CLOEXEC
    fd=os.open("/",flags)
    try:
        for part in p.parts[1:]:
            child=os.open(part,flags,dir_fd=fd)
            os.close(fd);fd=child
        info=os.fstat(fd)
        if not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.geteuid() or stat.S_IMODE(info.st_mode)!=0o700:
            raise SetupError("DIRECTORY_NOT_PRIVATE")
        return fd
    except BaseException:
        os.close(fd)
        raise


def _file(fd,name,limit,*,secret):
    flags=os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC|os.O_NONBLOCK
    f=os.open(name,flags,dir_fd=fd)
    with os.fdopen(f,"rb") as stream:
        s=os.fstat(stream.fileno())
        mode=stat.S_IMODE(s.st_mode)
        if (not stat.S_ISREG(s.st_mode) or s.st_nlink!=1 or s.st_uid!=os.geteuid()
            or (mode!=0o600 if secret else mode & 0o022 or mode & 0o7000)):
            raise SetupError("FILE_NOT_PRIVATE")
        value=stream.read(limit+1)
        if not value or len(value)>limit: raise SetupError("FILE_SIZE")
        return value


def _text(v,maximum):
    if type(v) is not str or not 1<=len(v)<=maximum or any(not 33<=ord(c)<=126 for c in v):
        raise SetupError("CONFIG_FIELD")
    return v


@dataclass(frozen=True,slots=True)
class LocalConfig:
    profile: str
    port: int
    discovery: bool
    issuer: str = field(repr=False)
    resource: str = field(repr=False)
    introspection_url: str = field(repr=False)
    introspection_client_id: str = field(repr=False)
    subject: str = field(repr=False)
    read_env_path: str|None = field(repr=False)
    artifact_sha256: str|None = field(repr=False)


def _config(raw):
    d=_json(raw)
    if set(d)!=_FIELDS or type(d["schema"]) is not int or d["schema"]!=1:
        raise SetupError("CONFIG_SCHEMA")
    profile=d["profile"];port=d["port"];discovery=d["discovery"]
    if (profile not in (CATALOG,ACCOUNT,UNIFIED) or type(port) is not int or not 1024<=port<=65535
        or type(discovery) is not bool or profile==ACCOUNT and discovery):
        raise SetupError("PROFILE_OR_PORT")
    issuer=_text(d["issuer"],1024);resource=_text(d["resource"],1024)
    endpoint=_text(d["introspection_url"],1024);client=_text(d["introspection_client_id"],1024);subject=_text(d["subject"],512)
    try:
        i=toronto_http._https(issuer);a=toronto_http._https(resource);e=toronto_http._https(endpoint)
    except (ValueError,TypeError):
        raise SetupError("HTTPS_IDENTITY") from None
    if any(v.hostname.endswith(".invalid") for v in (i,a,e)) or client.startswith("replace-with-") or subject.startswith("replace-with-"):
        raise SetupError("CONFIG_PLACEHOLDER")
    expected=toronto_account_http.PATH if profile==ACCOUNT else toronto_http.PATH
    # First self-hosted profile intentionally requires issuer-local introspection.
    # No redirect, fallback, alternate endpoint selected by RPC data, or cross-host secret relay.
    if (a.path!=expected or issuer==resource or e.netloc!=i.netloc or endpoint==issuer or endpoint==resource
        or e.path in (toronto_http.PATH,toronto_account_http.PATH) or (i.path.rstrip("/") and not e.path.startswith(i.path.rstrip("/")+"/"))):
        raise SetupError("RESOURCE_OR_ISSUER_SCOPE")
    read=d["read_env_path"]
    if read is not None:
        if type(read) is not str or len(read)>4096 or any(ord(c)<32 or ord(c)==127 for c in read):
            raise SetupError("READ_PROFILE_PATH")
        p=Path(read)
        if not p.is_absolute() or ".." in p.parts or p.name!="read.env":
            raise SetupError("READ_PROFILE_PATH")
    if profile==ACCOUNT and read is None: raise SetupError("ACCOUNT_READ_PROFILE_REQUIRED")
    if profile==UNIFIED and read is None: raise SetupError("UNIFIED_READ_PROFILE_REQUIRED")
    artifact=d["artifact_sha256"]
    if artifact is not None and (type(artifact) is not str or not _SHA.fullmatch(artifact)):
        raise SetupError("ARTIFACT_PIN_FORMAT")
    return LocalConfig(profile,port,discovery,issuer,resource,endpoint,client,subject,read,artifact)


def load_config(directory):
    try:
        fd=_directory(directory)
        try:
            config=_config(_file(fd,CONFIG_FILE,16_384,secret=True))
            raw=_file(fd,SECRET_FILE,4096,secret=True)
        finally:
            os.close(fd)
        secret=raw.decode("ascii").removesuffix("\n")
        _text(secret,4096)
    except SetupError:
        raise
    except (OSError,ValueError,TypeError,UnicodeError):
        raise SetupError("CONFIG_OR_SECRET_UNAVAILABLE") from None
    if config.read_env_path is not None:
        try: env=load_read_env(config.read_env_path)
        except (OSError,ValueError,TypeError):
            raise SetupError("TORONTO_READ_PROFILE_UNAVAILABLE") from None
        if config.profile in (ACCOUNT,UNIFIED) and env.proxy_address is None:
            raise SetupError("TORONTO_EXPECTED_PROXY_REQUIRED")
    return config,secret


def _artifact(config,release_dir):
    """Validate prior U98 receipt, not a proof of source provenance."""
    if config.artifact_sha256 is None or release_dir is None:
        return "UNVERIFIED_RECEIPT"
    try:
        path=Path(release_dir)
        fd=_directory(path)
        try: raw=_file(fd,RECEIPT_FILE,16_384,secret=False)
        finally: os.close(fd)
        value=_json(raw)
        if (set(value)!={"manifest_sha256","application_wheel","network","service_started"}
            or value["manifest_sha256"]!=config.artifact_sha256 or value["network"]!="NO_INDEX"
            or value["service_started"] is not False or type(value["application_wheel"]) is not str
            or not _WHEEL.fullmatch(value["application_wheel"])):
            return "RECEIPT_MISMATCH"
        version=importlib.metadata.version("simmer-master")
        if not value["application_wheel"].startswith("simmer_master-"+version.replace("-","_")+"-"):
            return "INSTALLED_VERSION_MISMATCH"
        venv=path/"venv"
        if Path(sys.prefix)!=venv or venv.is_symlink() or not venv.is_dir():
            return "INTERPRETER_NOT_FROM_RECEIPT"
        # Do not silently run an unrelated checkout injected by PYTHONPATH.
        if not Path(__file__).resolve(strict=True).is_relative_to(venv.resolve(strict=True)):
            return "MODULE_NOT_FROM_RECEIPT"
        return "MATCHED_LOCAL_INSTALL_RECEIPT"
    except (OSError,ValueError,TypeError,importlib.metadata.PackageNotFoundError):
        return "RECEIPT_UNAVAILABLE"


def _port_status(port):
    """Bind and release only loopback, not listen or contact any service."""
    with socket.socket() as sock:
        # As the server does on Linux: connections of a stopped process left in
        # TIME_WAIT do not block a restart; a listening socket still does.
        sock.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
        try: sock.bind(("127.0.0.1",port))
        except OSError: return "BLOCKED_PORT_UNAVAILABLE"
    return "LOOPBACK_BIND_AVAILABLE_AT_CHECK"


def _host_memory_counters():
    """Read both Linux-visible RAM counters from a single bounded snapshot."""
    try:
        with open("/proc/meminfo", "rb") as stream:
            raw = stream.read(65537)
        if not raw or len(raw) > 65536:
            return None, None
        counters = []
        for field in (b"MemTotal:", b"MemAvailable:"):
            values = [line.split() for line in raw.splitlines() if line.startswith(field)]
            if (len(values) != 1 or len(values[0]) != 3 or values[0][0] != field
                    or values[0][2] != b"kB" or not values[0][1].isdigit()):
                return None, None
            counters.append(int(values[0][1]))
        total, available = counters
        if total > 0 and 0 <= available <= total:
            return total * 1024, available * 1024
    except (OSError, ValueError):
        pass
    return None, None


def _resources(release_dir=None):
    total,available=_host_memory_counters()
    disk_scope="RELEASE_FILESYSTEM" if release_dir is not None else "CWD_FILESYSTEM"
    try: disk=shutil.disk_usage(release_dir if release_dir is not None else ".").free
    except (OSError,ValueError,TypeError): disk=None
    return {"os":platform.system(),"architecture":platform.machine(),
            "python_at_least_311":sys.version_info>=(3,11),
            "ram_total_bytes":total,"ram_available_bytes":available,"disk_free_bytes":disk,
            "disk_free_scope":disk_scope,"resource_h24":"NOT_RUN"}


def plan():
    return {
        "mode":"PLAN_ONLY","release":"REUSE_U98_SEALED_WHEELHOUSE",
        "profile_plans":[profile_setup.profile_plan(p) for p in profile_setup.PROFILES],
        "private_reads":[profile_setup.private_read_plan(n) for n in profile_setup.PRIVATE_READS],
        "profiles":{
            CATALOG:"LOCAL_READ_ONLY_SETUP_AVAILABLE",
            ACCOUNT:"LOCAL_READ_ONLY_SETUP_AVAILABLE_REQUIRES_OWNER_PIN",
            UNIFIED:"LOCAL_OPT_IN_READ_ONLY_SETUP_AVAILABLE_REQUIRES_OWNER_PIN",
            "KALSHI_DEMO":"EXISTING_LOCAL_COMPONENTS_NOT_ASSEMBLED_BY_THIS_WIZARD",
            "POLYMARKET_PAPER":"EXISTING_LOCAL_COMPONENTS_NOT_ASSEMBLED_BY_THIS_WIZARD",
            "PRODUCTION":"DISABLED_NOT_ENABLED_BY_THIS_WIZARD",
        },
        "steps":["VERIFY_APPROVED_SOURCE_AND_TRUSTED_WHEELHOUSE",
                 "INSTALL_IN_NEW_PRIVATE_RELEASE_WITH_EXISTING_OFFLINE_INSTALLER",
                 "CREATE_SEPARATE_OWNER_CONFIG_DIRECTORIES_AND_SECRETS_LOCALLY",
                 "CHECK_CONFIGURATION_AND_ARTIFACT_RECEIPT",
                 "EXPLICIT_FOREGROUND_LOOPBACK_ONLY_IF_READY",
                 "SEPARATE_OWNER_DECISION_FOR_PROTECTED_PUBLIC_INGRESS_AND_CLIENT_QUALIFICATION"],
        "network":"NOT_RUN","provider_calls":0,"public_ingress":False,"service_started":False,
        "operational_certification":"NOT_RUN","live_enabled":False,"write_enabled":False,
    }


def template(profile):
    if profile not in (CATALOG,ACCOUNT,UNIFIED): raise SetupError("PROFILE_OR_PORT")
    route=toronto_account_http.PATH if profile==ACCOUNT else toronto_http.PATH
    return {"schema":1,"profile":profile,"port":{CATALOG:18761,ACCOUNT:18762,UNIFIED:18763}[profile],
            "resource":"https://mcp.example.invalid"+route,
            "issuer":"https://auth.example.invalid/realms/simmer-mcp",
            "introspection_url":"https://auth.example.invalid/realms/simmer-mcp/protocol/openid-connect/token/introspect",
            "introspection_client_id":"replace-with-owner-introspection-client",
            "subject":"replace-with-exact-owner-subject",
            "discovery":profile in (CATALOG,UNIFIED),
            "read_env_path":None if profile==CATALOG else "/private/toronto/read.env",
            "artifact_sha256":None}


def _financial_guard():
    try: require_sim_process(os.environ)
    except FinancialBoundaryError: raise SetupError("FINANCIAL_CONFIGURATION_DENIED") from None


def _assemble(config,secret,release_dir):
    factory={CATALOG:toronto_http.application, ACCOUNT:toronto_account_http.application,
             UNIFIED:toronto_unified_http.application}[config.profile]
    args={"port":config.port,"issuer":config.issuer,"resource":config.resource,"subject":config.subject,
          "introspection_url":config.introspection_url,"introspection_client_id":config.introspection_client_id,
          "introspection_client_secret":secret,"read_env":config.read_env_path}
    if config.profile in (CATALOG,UNIFIED): args["discovery"]=config.discovery
    try: app=factory(**args)
    except (OSError,ValueError,TypeError,FinancialBoundaryError):
        raise SetupError("READ_ONLY_ASSEMBLY_REJECTED") from None
    artifact=_artifact(config,release_dir)
    port=_port_status(config.port)
    if config.profile==UNIFIED:
        c=12+(4 if config.discovery else 0)
        public=(((),0),((toronto_http.CATALOG,),c),
                ((toronto_http.CATALOG,toronto_http.MARKET),c+4))
        private=(((),0),((toronto_account_http.ACCOUNT,),8),
                 ((toronto_account_http.ACCOUNT,toronto_account_http.ORDERS),12))
        tool_expectations={"scope_combinations_expected":[
            {"required_scopes":list(a+b),"tools_expected":x+y}
            for a,x in public for b,y in private if a or b],
            "scope_grants_issued":False,"scope_grants_verified":"NOT_RUN"}
    else:
        expected=(8 if config.profile==ACCOUNT else 12+(4 if config.discovery else 0))
        extended=(12 if config.profile==ACCOUNT else expected+(4 if config.read_env_path is not None else 0))
        tool_expectations={"base_tools_expected":expected,"extended_tools_expected":extended}
    report=plan()|{
        "mode":"LOCAL_CONFIGURATION_CHECK","profile":config.profile,"config":"VALID_PRIVATE",
        "artifact":artifact,"source_provenance":"NOT_ATTESTED_BY_RECEIPT",
        "listener":"127.0.0.1","port":config.port,"port_check":port,
        "oauth_config":"ASSEMBLED_NOT_AUTHENTICATED",
        **tool_expectations,
        "resources":_resources(release_dir if artifact=="MATCHED_LOCAL_INSTALL_RECEIPT" else None),
        "local_launch_ready":artifact=="MATCHED_LOCAL_INSTALL_RECEIPT" and port=="LOOPBACK_BIND_AVAILABLE_AT_CHECK",
        "external_tls_oauth":"NOT_RUN","provider_authentic":"NOT_RUN","client_qualification":"NOT_RUN",
        "public_ingress_approval":"REQUIRED_SEPARATELY",
    }
    return config,app,report


def build(directory,release_dir=None):
    """Assemble existing read-only app, never network or listener at construction."""
    _financial_guard()
    config,secret=load_config(directory)
    return _assemble(config,secret,release_dir)


def check_pair(catalog_dir,account_dir,release_dir=None):
    """Check the recommended two-resource self-hosted layout, not deploy it."""
    _financial_guard()
    cat,cat_secret=load_config(catalog_dir)
    acc,acc_secret=load_config(account_dir)
    if (cat.profile!=CATALOG or acc.profile!=ACCOUNT or cat.port==acc.port
        or cat.resource==acc.resource or cat.issuer!=acc.issuer or cat.subject!=acc.subject
        or cat.introspection_client_id==acc.introspection_client_id
        or compare_digest(cat_secret,acc_secret)
        or cat.artifact_sha256!=acc.artifact_sha256):
        raise SetupError("PAIR_IDENTITY_OR_ISOLATION")
    _,_,left=_assemble(cat,cat_secret,release_dir)
    _,_,right=_assemble(acc,acc_secret,release_dir)
    return {"mode":"TWO_RESOURCE_CONFIGURATION_CHECK","catalog":left,"account":right,
            "same_public_origin":urlsplit(cat.resource).netloc==urlsplit(acc.resource).netloc,
            "local_launch_ready":left["local_launch_ready"] and right["local_launch_ready"],
            "public_ingress":False,"service_started":False,"network":"NOT_RUN",
            "operational_certification":"NOT_RUN"}


class _PrivateParser(argparse.ArgumentParser):
    def error(self,message):
        # argparse messages repeat the supplied value, which may be private.
        raise SetupError("ARGUMENTS_INVALID")


def main(argv=None):
    parser=_PrivateParser(description=__doc__)
    group=parser.add_mutually_exclusive_group()
    group.add_argument("--plan",action="store_true")
    group.add_argument("--template",choices=(CATALOG,ACCOUNT,UNIFIED))
    group.add_argument("--check",action="store_true")
    group.add_argument("--check-pair",action="store_true")
    group.add_argument("--serve",action="store_true")
    group.add_argument("--profile-plan",choices=profile_setup.PROFILES)
    group.add_argument("--check-public-profile",choices=profile_setup.PUBLIC_PROFILES)
    group.add_argument("--check-private-read",choices=tuple(profile_setup.PRIVATE_READS))
    parser.add_argument("--private-file")
    parser.add_argument("--artifact-sha256")
    parser.add_argument("--config-dir")
    parser.add_argument("--release-dir")
    parser.add_argument("--account-config-dir")
    try:
        args=parser.parse_args(argv)
        if args.private_file is not None and not args.check_private_read: raise SetupError("ACTION_ARGUMENTS")
        if args.profile_plan:
            if args.config_dir or args.release_dir or args.account_config_dir or args.artifact_sha256:
                raise SetupError("ACTION_ARGUMENTS")
            print(json.dumps(profile_setup.profile_plan(args.profile_plan),sort_keys=True));return 0
        if args.check_public_profile or args.check_private_read:
            if (args.config_dir or args.account_config_dir or not args.release_dir or not args.artifact_sha256
                    or args.check_private_read and not args.private_file):
                raise SetupError("ACTION_ARGUMENTS")
            if not _SHA.fullmatch(args.artifact_sha256):
                raise SetupError("ARTIFACT_PIN_FORMAT")
            _financial_guard()
            artifact=_artifact(SimpleNamespace(artifact_sha256=args.artifact_sha256),args.release_dir)
            if artifact!="MATCHED_LOCAL_INSTALL_RECEIPT":
                print(json.dumps({"mode":"BLOCKED","code":"LOCAL_RELEASE_RECEIPT_NOT_VERIFIED",
                                  "artifact":artifact,"service_started":False,"public_ingress":False}))
                return 2
            try:
                report=asyncio.run(
                    profile_setup.inspect_public_profile(args.check_public_profile) if args.check_public_profile
                    else profile_setup.inspect_private_read(args.check_private_read,args.private_file))
            except (profile_setup.ProfileSetupError,FinancialBoundaryError):
                raise
            except Exception:  # an unforeseen failure must not end in a traceback with local paths
                raise SetupError("LOCAL_CHECK_FAILED") from None
            report.update(artifact=artifact,source_provenance="NOT_ATTESTED_BY_RECEIPT",
                          local_launch_ready=False,resources=_resources(args.release_dir))
            print(json.dumps(report,sort_keys=True));return 0
        if args.artifact_sha256 is not None: raise SetupError("ACTION_ARGUMENTS")
        if args.template or args.plan or not (args.check or args.check_pair or args.serve):
            if args.config_dir or args.release_dir or args.account_config_dir: raise SetupError("ACTION_ARGUMENTS")
            outcome=template(args.template) if args.template else plan()
            print(json.dumps(outcome,sort_keys=True));return 0
        if args.config_dir is None: raise SetupError("CONFIG_DIRECTORY_REQUIRED")
        if args.check_pair:
            if args.account_config_dir is None: raise SetupError("CONFIG_DIRECTORY_REQUIRED")
            report=check_pair(args.config_dir,args.account_config_dir,args.release_dir)
            print(json.dumps(report,sort_keys=True));return 0 if report["local_launch_ready"] else 2
        if args.account_config_dir is not None: raise SetupError("ACTION_ARGUMENTS")
        config,app,report=build(args.config_dir,args.release_dir)
        if not args.serve:
            print(json.dumps(report,sort_keys=True));return 0 if report["local_launch_ready"] else 2
        if not report["local_launch_ready"]: raise SetupError("LOCAL_LAUNCH_PREREQUISITES")
        # No proxy/public binding, provisioning, service installation or background process.
        uvicorn.run(app,host="127.0.0.1",port=config.port,proxy_headers=False,
                    access_log=False,server_header=False,ws="none",
                    timeout_keep_alive=5,limit_concurrency=20,log_level="warning",workers=1,reload=False)
        return 0
    except (SetupError,profile_setup.ProfileSetupError) as exc:
        print(json.dumps({"mode":"BLOCKED","code":str(exc),"service_started":False,
                          "public_ingress":False,"live_enabled":False,"write_enabled":False}),file=sys.stderr)
        return 2
    except (OSError,ValueError,TypeError,FinancialBoundaryError):
        print('{"mode":"BLOCKED","code":"SETUP_FAILED","public_ingress":false}',file=sys.stderr)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
