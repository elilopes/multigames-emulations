from __future__ import annotations
import base64, hashlib, ipaddress, json, os, re, shutil, socket, subprocess, sys, threading, urllib.parse, urllib.request, zipfile
from pathlib import Path, PurePosixPath
from typing import Optional
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from homebrew_sources import search_sources
from integrations import router as integrations_router, set_game_presence
from oauth_integrations import router as oauth_integrations_router

ROOT=Path(__file__).resolve().parent
MANIFESTS=json.loads((ROOT/"console_manifests.json").read_text(encoding="utf-8"))
DATA=Path(os.getenv("MULTIGAMES_DATA",Path.home()/"AppData/Local/MultiGames"))
DATA.mkdir(parents=True,exist_ok=True)
LIBRARY=DATA/"library"; LIBRARY.mkdir(exist_ok=True)
PROFILE_FILE=DATA/"emulators.json"; GAME_FILE=DATA/"games.json"; CATALOG=json.loads((ROOT/"catalog.json").read_text(encoding="utf-8"))
# Runner process supervision: process trees, diagnostics, resource sampling and log capture.
from runner_supervisor import RunnerSupervisor
PROCESS_FILE=DATA/"runner_processes.json"
SUPERVISOR=RunnerSupervisor(DATA)
app=FastAPI(title="MultiGames Windows Companion",version="0.6.0")
app.add_middleware(CORSMiddleware,allow_origins=["http://localhost:5173","http://127.0.0.1:5173"],allow_methods=["*"],allow_headers=["*"])
app.include_router(integrations_router)
app.include_router(oauth_integrations_router)
def tracked_spawn(command,cwd,metadata):
 proc=SUPERVISOR.spawn(command,cwd,metadata,metadata.get("fallback_candidates",[]))
 try:set_game_presence(metadata)
 except Exception:pass
 return proc
def process_snapshot():return SUPERVISOR.snapshot()
@app.get("/api/runners/processes")
def runner_processes():return {"items":process_snapshot()}
@app.post("/api/runners/processes/{pid}/stop")
def stop_runner_process(pid:int):
 if not SUPERVISOR.stop(pid):raise HTTPException(404,"Processo não pertence à sessão atual do Companion.")
 return {"ok":True,"pid":pid,"message":"Encerramento enviado ao Runner e aos processos descendentes."}
@app.get("/api/runners/processes/{pid}/log")
def runner_process_log(pid:int,lines:int=200):
 row=next((x for x in process_snapshot() if x.get("pid")==pid),None)
 if not row:raise HTTPException(404,"Registro do processo não encontrado.")
 path=Path(row.get("log_file",""))
 if not path.is_file():return {"pid":pid,"log_file":str(path),"content":""}
 try:content="".join(path.read_text(encoding="utf-8",errors="replace").splitlines(keepends=True)[-max(1,min(lines,1000)):])
 except OSError as exc:raise HTTPException(500,"Não foi possível ler o log: "+str(exc))
 return {"pid":pid,"log_file":str(path),"content":content}


# Universal Runner registry: runners are engines/tools with explicit execution metadata.
RUNNER_FILE=DATA/"runners.json"
RUNNER_TYPES={"emulator","port","homebrew","compatibility","translation","utility"}
def runners():return read_json(RUNNER_FILE,[])
class RunnerRecord(BaseModel):
 id:str; name:str; runner_type:str; platforms:list[str]=[]; executable:str=""; args:str="{rom}"; source_url:Optional[str]=None; notes:str=""; enabled:bool=True; install_dir:Optional[str]=None
class RunnerDelete(BaseModel): id:str
@app.get("/api/runners")
def runner_registry():
 return {"items":runners(),"types":sorted(RUNNER_TYPES),"built_in_emulators":detect_installed()}
@app.post("/api/runners")
def add_runner(req:RunnerRecord):
 if req.runner_type not in RUNNER_TYPES:raise HTTPException(400,"Tipo de Runner inválido.")
 if req.executable and not Path(req.executable).is_file():raise HTTPException(400,"Executável do Runner não encontrado.")
 items=[x for x in runners() if x.get("id")!=req.id]+[req.model_dump()]
 write_json(RUNNER_FILE,items);return {"ok":True,"items":items}
# Universal Runner dispatcher shared by registered executable engines.
class RunnerDispatch(BaseModel):
 runner_id:str; game_path:str; platform:str=""; extra_args:list[str]=[]; fallback_candidates:list[dict]=[]
@app.post("/api/runners/dispatch")
def runner_dispatch(req:RunnerDispatch):
 path=Path(req.game_path).resolve()
 if not path.is_file():raise HTTPException(404,"Arquivo de jogo/conteúdo não encontrado.")
 runner=next((x for x in runners() if x.get("id")==req.runner_id),None)
 if not runner:raise HTTPException(404,"Runner não cadastrado.")
 if not runner.get("enabled",True):raise HTTPException(400,"Runner desativado.")
 exe=Path(runner.get("executable","")).resolve()
 if not exe.is_file():raise HTTPException(404,"Executável do Runner não configurado.")
 supported=[str(x).lower() for x in runner.get("platforms",[]) if str(x).strip()]
 if req.platform and supported and req.platform.lower() not in supported and "all" not in supported and "*" not in supported:raise HTTPException(400,"Runner não declara suporte a "+req.platform)
 import shlex
 try:args=shlex.split(runner.get("args","{rom}"),posix=False)
 except ValueError:raise HTTPException(400,"Argumentos inválidos no Runner.")
 vals={"{rom}":str(path),"{game}":str(path),"{platform}":req.platform,"{runner_dir}":str(Path(runner.get("install_dir") or exe.parent).resolve())}
 args=[a.replace("{rom}",vals["{rom}"]).replace("{game}",vals["{game}"]).replace("{platform}",vals["{platform}"]).replace("{runner_dir}",vals["{runner_dir}"]) for a in args]+req.extra_args
 try:tracked_spawn([str(exe),*args],Path(runner.get("install_dir") or exe.parent).resolve(),{"runner_id":runner["id"],"runner_name":runner.get("name"),"game_path":str(path),"platform":req.platform,"fallback_candidates":req.fallback_candidates})
 except Exception as e:raise HTTPException(500,"Falha ao iniciar Runner: "+str(e))
 return {"ok":True,"runner_id":runner["id"],"runner_name":runner.get("name"),"message":"Runner iniciado."}
@app.get("/api/runners/catalog")
def runner_catalog():
 try:return json.loads((ROOT/"runner_catalog.json").read_text(encoding="utf-8"))
 except Exception:return {"types":sorted(RUNNER_TYPES),"entries":[]}

# Console defaults and per-game dispatch across custom Runners and emulator profiles.
DEFAULT_RUNNERS_FILE=DATA/"runner_defaults.json"
class RunnerDefault(BaseModel): platform:str; runner_id:str
@app.get("/api/runners/options")
def runner_options():
 custom=[dict(x,source="custom") for x in runners()]
 detected=[dict(x,source="emulator-profile") for x in detect_installed()+profiles() if x.get("executable")]
 unique={x["id"]:x for x in detected};unique.update({x["id"]:x for x in custom})
 return {"items":list(unique.values()),"defaults":read_json(DEFAULT_RUNNERS_FILE,{})}
@app.post("/api/runners/default")
def set_runner_default(req:RunnerDefault):
 options=runner_options()["items"]
 if not any(x.get("id")==req.runner_id for x in options):raise HTTPException(404,"Runner não encontrado.")
 defaults=read_json(DEFAULT_RUNNERS_FILE,{});defaults[req.platform.lower()]=req.runner_id;write_json(DEFAULT_RUNNERS_FILE,defaults);return {"ok":True,"defaults":defaults}

@app.delete("/api/runners/{runner_id}")
def remove_runner(runner_id:str):
 write_json(RUNNER_FILE,[x for x in runners() if x.get("id")!=runner_id]);return {"ok":True}

class Profile(BaseModel):
 id:str; name:str; platform:str; core:str=""; executable:str; args:str="{rom}"
class InstallRequest(BaseModel):
 repo:str
class LaunchRequest(BaseModel):
 game_id:str
class AssociateRequest(BaseModel):
 game_id:str; emulator_id:str
class ProfileLaunch(BaseModel):
 game_path:str; platform:str; emulator_id:Optional[str]=None

def read_json(path,default):
 try:return json.loads(path.read_text(encoding="utf-8"))
 except (OSError,ValueError):return default
def write_json(path,data):path.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")
def http_json(url):
 req=urllib.request.Request(url,headers={"User-Agent":"MultiGames-Launcher/0.4","Accept":"application/vnd.github+json"})
 with urllib.request.urlopen(req,timeout=25) as r:return json.loads(r.read().decode("utf-8"))
def profiles():return read_json(PROFILE_FILE,[])
def games():return read_json(GAME_FILE,[])
def detect_paths():
 local=Path(os.getenv("LOCALAPPDATA",Path.home()/"AppData/Local")); pf=Path(os.getenv("ProgramFiles","C:/Program Files")); x86=Path(os.getenv("ProgramFiles(x86)","C:/Program Files (x86)"))
 return {"retroarch":[local/"Programs/RetroArch/retroarch.exe",pf/"RetroArch/retroarch.exe",x86/"RetroArch/retroarch.exe"],"duckstation":[pf/"DuckStation/duckstation-qt-x64-ReleaseLTCG.exe",pf/"DuckStation/duckstation.exe"],"pcsx2":[local/"Programs/PCSX2/pcsx2-qt.exe",pf/"PCSX2/pcsx2-qt.exe"],"ppsspp":[pf/"PPSSPP/PPSSPPWindows64.exe",local/"Programs/PPSSPP/PPSSPPWindows64.exe"],"dolphin":[pf/"Dolphin/Dolphin.exe"],"rpcs3":[pf/"RPCS3/rpcs3.exe"],"mame":[pf/"MAME/mame.exe"]}
def detect_installed():
 found=[]
 paths=detect_paths()
 for item in CATALOG:
  exe=next((p for p in paths.get(item["id"],[]) if p.is_file()),None)
  if exe:found.append({"id":item["id"],"name":item["name"],"platform":", ".join(item["platforms"]),"core":"","executable":str(exe),"args":item["args"],"detected":True})
 for p in profiles():
  if p.get("executable") and Path(p["executable"]).is_file() and not any(x["executable"].lower()==p["executable"].lower() for x in found):found.append(p)
 return found
def get_profile(pid):
 return next((p for p in detect_installed()+profiles() if p.get("id")==pid),None)
def github_releases(repo):
 if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+",repo):raise HTTPException(400,"Repositório GitHub inválido.")
 info=http_json("https://api.github.com/repos/"+repo)
 license_data=info.get("license") or {}
 spdx=(license_data.get("spdx_id") or "").upper()
 # Legal status is informational only; the user decides whether to download/use the project.
 dependencies=[]
 try:
  manifest=http_json("https://api.github.com/repos/"+repo+"/contents/multigames.json")
  raw=base64.b64decode(manifest.get("content","")).decode("utf-8")
  declared=json.loads(raw).get("dependencies",[])
  approved_ids={"Microsoft.VCRedist.2015+.x64","Microsoft.DotNet.DesktopRuntime.8","Microsoft.DotNet.DesktopRuntime.9"}
  dependencies=[{"id":x,"approved":x in approved_ids} for x in declared if isinstance(x,str)]
 except Exception:pass
 releases=http_json("https://api.github.com/repos/"+repo+"/releases?per_page=5")
 result=[]
 for rel in releases:
  assets=[]
  for a in rel.get("assets",[]):
   url=a.get("browser_download_url","")
   if url.startswith("https://github.com/") and a.get("name","").lower().endswith(".zip") and a.get("size",0)<=1_500_000_000:
    assets.append({"name":a["name"],"url":url,"size":a["size"]})
  if assets:result.append({"tag":rel.get("tag_name"),"name":rel.get("name") or rel.get("tag_name"),"assets":assets})
 return {"repo":repo,"name":info.get("full_name"),"description":info.get("description"),"license":spdx,"approved":True,"releases":result,"html_url":info.get("html_url"),"dependencies":dependencies}
@app.get("/api/health")
def health():return {"ok":True,"platform":sys.platform,"version":"0.4.0","library":str(LIBRARY)}
@app.get("/api/emulators/detect")
def detect():return {"items":detect_installed()}
@app.get("/api/emulators/catalog")
def catalog():
 installed={x["id"] for x in detect_installed()}
 return {"items":[{**x,"installed":x["id"] in installed} for x in CATALOG]}
@app.get("/api/emulators/profiles")
def list_profiles():return {"items":profiles()}
@app.post("/api/emulators/profiles")
def save_profile(p:Profile):
 if not Path(p.executable).is_file():raise HTTPException(400,"Executável não encontrado.")
 items=[x for x in profiles() if x.get("id")!=p.id]+[p.model_dump()];write_json(PROFILE_FILE,items);return {"ok":True,"items":items}
@app.delete("/api/emulators/profiles/{pid}")
def delete_profile(pid:str):
 write_json(PROFILE_FILE,[x for x in profiles() if x.get("id")!=pid]);return {"ok":True}
@app.post("/api/emulators/install")
def install_emulator(req:InstallRequest):
 item=next((x for x in CATALOG if x["id"]==req.repo),None)
 if not item:raise HTTPException(404,"Emulador não encontrado.")
 if sys.platform!="win32":raise HTTPException(400,"Instalação automática disponível apenas no Windows.")
 winget=shutil.which("winget")
 if not winget:raise HTTPException(400,"winget não encontrado.")
 result=subprocess.run([winget,"install","--id",item["winget_id"],"--exact","--source","winget"],capture_output=True,text=True,timeout=1800)
 if result.returncode:raise HTTPException(500,(result.stderr or result.stdout)[-1500:])
 return {"ok":True,"message":item["name"]+" instalado."}
@app.get("/api/files/pick")
def pick_file(kind:str="game"):
 if sys.platform!="win32":raise HTTPException(400,"Seletor nativo disponível no Windows.")
 try:
  import tkinter as tk
  from tkinter import filedialog
  root=tk.Tk();root.withdraw();root.attributes("-topmost",True)
  if kind=="executable":value=filedialog.askopenfilename(title="Selecione o executável",filetypes=[("Executáveis","*.exe"),("Todos","*.*")])
  elif kind=="folder":value=filedialog.askdirectory(title="Selecione a pasta")
  else:value=filedialog.askopenfilename(title="Selecione o jogo",filetypes=[("Arquivos de jogos","*.nes *.sfc *.smc *.gb *.gba *.iso *.cue *.chd *.zip *.7z *.elf *.exe"),("Todos","*.*")])
  root.destroy()
  return {"path":value or ""}
 except Exception as e:raise HTTPException(500,"Não foi possível abrir o seletor nativo: "+str(e))
class ImportGame(BaseModel):
 id:str; title:str; consoleId:str; file:str; emulator_id:Optional[str]=None
@app.post("/api/games/import")
def import_game(req:ImportGame):
 path=Path(req.file).resolve()
 if not path.is_file():raise HTTPException(404,"Arquivo não encontrado.")
 native=path.suffix.lower()==".exe"
 game={"id":req.id,"title":req.title,"consoleId":req.consoleId,"file":str(path),"type":"native" if native else "rom","executable":str(path) if native else None,"emulator_id":req.emulator_id,"installed":True}
 items=[g for g in games() if g.get("id")!=game["id"]]+[game];write_json(GAME_FILE,items);return {"ok":True,"game":game}
# Compatibility scoring, game-specific associations, and ordered fallback.
COMPAT_FILE=DATA/"runner_compatibility.json"
class RunnerAssociation(BaseModel):
 game_id:str; runner_id:str
class CompatibilityRule(BaseModel):
 platform:str; runner_id:str; score:int=50; notes:str=""
class GameRunnerChoice(BaseModel):
 game_id:str; runner_id:str
class RunnerLaunch(BaseModel):
 game_id:str
@app.get("/api/runners/compatibility")
def compatibility_rules(): return {"items":read_json(COMPAT_FILE,{})}
@app.post("/api/runners/compatibility")
def save_compatibility(req:CompatibilityRule):
 data=read_json(COMPAT_FILE,{});key=req.platform.strip().lower()
 data.setdefault(key,{})[req.runner_id]={"score":max(0,min(100,req.score)),"notes":req.notes}
 write_json(COMPAT_FILE,data);return {"ok":True,"items":data}
def platform_key(p):return str(p or "").strip().lower()
def runner_supports(x,platform):
 supported=[platform_key(v) for v in x.get("platforms",[]) if v]
 key=platform_key(platform)
 return not supported or key in supported or "all" in supported or "*" in supported or key in ",".join(supported)
def ranked_runner_options(platform,game):
 opts=runner_options()["items"];compat=read_json(COMPAT_FILE,{}).get(platform_key(platform),{})
 default=read_json(DEFAULT_RUNNERS_FILE,{}).get(platform_key(platform))
 associated=game.get("runner_id")
 scored=[]
 for x in opts:
  if not x.get("enabled",True) or not runner_supports(x,platform):continue
  score=int(compat.get(x["id"],{}).get("score",50))
  if x.get("id")==associated:score+=1000
  if x.get("id")==default:score+=500
  if x.get("detected"):score+=25
  scored.append((score,x))
 return [x for _,x in sorted(scored,key=lambda z:z[0],reverse=True)]
def handle_runner_failure(row,reason):
 metadata=row.get("metadata",{})
 candidates=metadata.get("fallback_candidates") or []
 if not candidates:return
 next_runner=candidates[0]
 remaining=candidates[1:]
 try:
  SUPERVISOR.stop(row["pid"])
  result=launch_option(next_runner,metadata.get("game_path",""),metadata.get("platform",""),remaining)
  SUPERVISOR._update(row["pid"],{"status":"failed_fallback_started","failure_reason":reason,"fallback_runner":next_runner.get("name") or next_runner.get("id"),"fallback_message":"Runner alternativo iniciado."})
 except Exception as exc:
  SUPERVISOR._update(row["pid"],{"status":"failed_no_fallback","failure_reason":reason,"fallback_error":str(exc)[:500]})
SUPERVISOR.on_failure=handle_runner_failure
def launch_option(x,path,platform,fallback_candidates=None):
 if x.get("source")=="custom" or any(r.get("id")==x.get("id") for r in runners()):
  return runner_dispatch(RunnerDispatch(runner_id=x["id"],game_path=path,platform=platform,fallback_candidates=fallback_candidates or []))
 emu=get_profile(x["id"])
 if not emu:raise HTTPException(404,"Perfil de emulador não encontrado.")
 import shlex
 args=shlex.split(emu.get("args","{rom}"),posix=False)
 resolved=str(Path(path).resolve())
 args=[a.replace("{rom}",resolved).replace("{core}",emu.get("core","")) for a in args]
 if not any(resolved in a for a in args):args.append(resolved)
 tracked_spawn([emu["executable"],*args],Path(emu["executable"]).parent,{"runner_id":emu["id"],"runner_name":emu.get("name"),"game_path":resolved,"platform":platform,"fallback_candidates":fallback_candidates or []})
 return {"ok":True,"message":"Runner iniciado e monitorado."}
@app.post("/api/games/runner-associate")
def runner_associate(req:RunnerAssociation):
 items=games();g=next((x for x in items if x.get("id")==req.game_id),None)
 if not g:raise HTTPException(404,"Jogo não encontrado.")
 if req.runner_id and not any(x.get("id")==req.runner_id for x in runner_options()["items"]):raise HTTPException(404,"Runner/perfil não encontrado.")
 if req.runner_id:g["runner_id"]=req.runner_id
 else:g.pop("runner_id",None)
 write_json(GAME_FILE,items);return {"ok":True,"game":g}
@app.post("/api/games/launch-runner")
def launch_runner_game(req:LaunchRequest):
 g=next((x for x in games() if x.get("id")==req.game_id),None)
 if not g:raise HTTPException(404,"Jogo não encontrado.")
 path=str(g.get("launch_file") or g.get("file") or g.get("executable") or "")
 if not Path(path).is_file():raise HTTPException(404,"Arquivo do jogo não encontrado.")
 platform=g.get("consoleId","")
 choices=ranked_runner_options(platform,g)
 if not choices:raise HTTPException(400,"Nenhum Runner elegível configurado para esta plataforma.")
 errors=[]
 for index,x in enumerate(choices):
  remaining=choices[index+1:]
  try:
   result=launch_option(x,path,platform,remaining)
   return {"ok":True,"runner_id":x["id"],"runner_name":x.get("name"),"fallback_used":False,"fallback_armed":bool(remaining),"attempted":index+1,"message":result.get("message","Runner iniciado e monitorado.")}
  except HTTPException as e:errors.append(x.get("name",x["id"])+": "+str(e.detail))
  except Exception as e:errors.append(x.get("name",x["id"])+": "+str(e))
 raise HTTPException(500,"Falha ao iniciar os Runners elegíveis: "+" | ".join(errors))
@app.get("/api/games")
def library():return {"items":games()}
@app.post("/api/games/associate")
def associate(req:AssociateRequest):
 items=games();game=next((g for g in items if g.get("id")==req.game_id),None)
 if not game:raise HTTPException(404,"Jogo não encontrado.")
 if not get_profile(req.emulator_id):raise HTTPException(404,"Perfil de emulador não encontrado.")
 game["emulator_id"]=req.emulator_id;write_json(GAME_FILE,items);return {"ok":True,"game":game}
@app.post("/api/games/launch")
def launch(req:LaunchRequest):
 game=next((g for g in games() if g.get("id")==req.game_id),None)
 if not game:raise HTTPException(404,"Jogo não encontrado na biblioteca.")
 if game.get("type")=="native":
  exe=Path(game.get("executable") or game.get("file",""))
  if not exe.is_file():raise HTTPException(404,"Executável do port não encontrado.")
  tracked_spawn([str(exe)],exe.parent,{"game_id":game.get("id"),"game_title":game.get("title"),"platform":game.get("consoleId")});return {"ok":True,"message":"Port iniciado."}
 path=Path(game.get("file",""))
 if not path.is_file():raise HTTPException(404,"Arquivo do jogo não encontrado.")
 emu=get_profile(game.get("emulator_id",""))
 if not emu:raise HTTPException(400,"Associe um perfil de emulador a este jogo.")
 import shlex
 try:args=shlex.split(emu.get("args","{rom}"),posix=False)
 except ValueError:raise HTTPException(400,"Argumentos inválidos no perfil.")
 args=[a.replace("{rom}",str(path.resolve())).replace("{core}",emu.get("core","")) for a in args]
 if not any(str(path.resolve()) in a for a in args):args.append(str(path.resolve()))
 tracked_spawn([emu["executable"],*args],Path(emu["executable"]).parent,{"runner_id":emu.get("id"),"runner_name":emu.get("name"),"game_path":str(path),"platform":game.get("consoleId","")})
 return {"ok":True,"message":"Jogo iniciado."}
@app.post("/api/games/launch-path")
def launch_path(req:ProfileLaunch):
 path=Path(req.game_path).resolve()
 if not path.is_file():raise HTTPException(404,"Arquivo não encontrado.")
 emu=get_profile(req.emulator_id or "")
 if not emu:raise HTTPException(400,"Perfil de emulador não encontrado.")
 import shlex
 args=shlex.split(emu.get("args","{rom}"),posix=False);args=[a.replace("{rom}",str(path)).replace("{core}",emu.get("core","")) for a in args]
 if not any(str(path) in a for a in args):args.append(str(path))
 tracked_spawn([emu["executable"],*args],Path(emu["executable"]).parent,{"runner_id":emu.get("id"),"game_path":str(path),"platform":req.platform});return {"ok":True,"message":"Jogo iniciado."}
@app.get("/api/homebrew/manifest")
def homebrew_manifest(console:str="all"):
 if console=="all":return MANIFESTS
 item=MANIFESTS.get("consoles",{}).get(console.lower())
 if not item:raise HTTPException(404,"Manifesto não encontrado para este console.")
 return {"version":MANIFESTS.get("version",1),"console_id":console.lower(),"manifest":item,"policy":MANIFESTS.get("installation_policy",{})}
@app.get("/api/homebrew/search")
def search_homebrew(console:str="all",q:str=""):
 terms={"nes":"topic:nes","snes":"topic:snes","megadrive":"topic:sega-genesis","psp":"topic:psp-homebrew","n64":"topic:nintendo-64","arcade":"topic:arcade","ps1":"topic:playstation-homebrew","ps2":"topic:ps2-homebrew","ps3":"topic:ps3-homebrew"}
 query=(terms.get(console.lower(),"topic:homebrew") if console!="all" else "topic:homebrew")+" topic:game"
 if q:query+=" "+q
 items=[]
 try:
  data=http_json("https://api.github.com/search/repositories?q="+urllib.parse.quote(query)+"&sort=updated&per_page=25")
  for x in data.get("items",[]):
   lic=(x.get("license") or {}).get("spdx_id") or ""
   items.append({"id":x["full_name"],"name":x["name"],"repo":x["full_name"],"description":x.get("description") or "Projeto sem descrição","console":console,"license":lic or "Não identificada","stars":x.get("stargazers_count",0),"url":x["html_url"],"source":"GitHub","installable":bool(lic),"install_mode":"github_release","notice":"A instalação ainda depende da inspeção do release e da licença."})
 except Exception:
  # Continue with independent source adapters when GitHub search is unavailable.
  pass
 if console in MANIFESTS.get("consoles",{}):
  items.extend(search_sources(console,q))
 elif console=="all":
  for platform in ("nes","snes","megadrive"):
   items.extend(search_sources(platform,q))
 # Prefer verified GitHub projects but retain manual-review source pages.
 seen=set(); unique=[]
 for item in items:
  key=(item.get("source",""),item.get("url","").rstrip("/"))
  if key not in seen:seen.add(key);unique.append(item)
 return {"items":unique[:50],"source":"GitHub + PDRoms + itch.io + SMS Power!","notice":"Resultados externos são páginas oficiais para avaliação. Apenas releases GitHub com licença aprovada podem seguir o fluxo automatizado; os demais exigem revisão e download manual."}
@app.get("/api/homebrew/releases")
def homebrew_releases(repo:str):return github_releases(repo)
def safe_extract(archive:Path,dest:Path):
 with zipfile.ZipFile(archive) as z:
  for info in z.infolist():
   target=(dest/info.filename).resolve()
   if dest.resolve() not in target.parents and target!=dest.resolve():raise HTTPException(400,"Arquivo compactado contém caminho inválido.")
   if info.file_size>1_000_000_000:raise HTTPException(400,"Arquivo interno excede limite de 1 GB.")
  z.extractall(dest)
@app.post("/api/homebrew/install")
def install_homebrew(req:InstallRequest):
 if sys.platform!="win32":raise HTTPException(400,"Instalação de ports nativa disponível no Windows.")
 meta=github_releases(req.repo)
 if not meta.get("releases"):raise HTTPException(400,"Nenhum release com pacote compatível foi encontrado.")
 # Never silently select assets; user must choose a release asset through /install-asset.
 return {"ok":True,"repo":meta["repo"],"license":meta["license"],"releases":meta["releases"],"message":"Selecione o pacote do release para continuar."}
class AssetInstall(BaseModel):
 repo:str; asset_url:str; title:str; console:str; emulator_id:Optional[str]=None
@app.post("/api/homebrew/install-asset")
def install_asset(req:AssetInstall):
 meta=github_releases(req.repo)
 
 allowed={a["url"] for rel in meta["releases"] for a in rel["assets"]}
 if req.asset_url not in allowed:raise HTTPException(400,"Download não pertence aos releases validados deste repositório.")
 parsed=urllib.parse.urlparse(req.asset_url)
 if parsed.scheme!="https" or parsed.netloc.lower()!="github.com":raise HTTPException(400,"Host de download não permitido.")
 slug=re.sub(r"[^A-Za-z0-9_.-]+","-",req.repo)
 folder=LIBRARY/slug;folder.mkdir(parents=True,exist_ok=True)
 archive=folder/Path(parsed.path).name
 try:
  urllib.request.urlretrieve(req.asset_url,archive)
  digest=_sha256_file(archive)
  if archive.suffix.lower()==".zip":safe_extract(archive,folder)
  else:raise HTTPException(400,"Por segurança, nesta versão somente pacotes ZIP são extraídos automaticamente.")
 except HTTPException:raise
 except Exception as e:raise HTTPException(502,"Falha no download: "+str(e))
 game={"id":"hb-"+slug,"title":req.title or meta["name"],"consoleId":req.console,"file":str(archive),"install_dir":str(folder),"type":"homebrew-package","repo":req.repo,"license":meta["license"],"sha256":digest,"emulator_id":req.emulator_id,"installed":True}
 items=[g for g in games() if g.get("id")!=game["id"]]+[game];write_json(GAME_FILE,items)
 return {"ok":True,"game":game,"sha256":digest,"message":"Pacote baixado, SHA-256 calculado e ZIP extraído. Selecione o executável/ROM principal na pasta instalada para concluir a configuração."}
class UrlDownload(BaseModel):
 url:str; title:Optional[str]=None; console:str; emulator_id:Optional[str]=None

def _validate_public_https(url:str):
 parsed=urllib.parse.urlparse(url)
 if parsed.scheme!="https" or not parsed.hostname or parsed.username or parsed.password:
  raise HTTPException(400,"Informe um link HTTPS público válido.")
 host=parsed.hostname.lower()
 if host in {"localhost"} or host.endswith((".localhost",".local")):
  raise HTTPException(400,"O link precisa apontar para um host público.")
 try: addresses={x[4][0] for x in socket.getaddrinfo(host,None)}
 except OSError: raise HTTPException(400,"Não foi possível resolver o host do link.")
 for addr in addresses:
  ip=ipaddress.ip_address(addr.split("%")[0])
  if not ip.is_global:raise HTTPException(400,"Links para endereços de rede privada/local não são aceitos.")
 return parsed

class _PublicRedirect(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,req,fp,code,msg,headers,newurl):
  _validate_public_https(newurl)
  return super().redirect_request(req,fp,code,msg,headers,newurl)

def _sha256_file(path:Path):
 digest=hashlib.sha256()
 with path.open("rb") as stream:
  for chunk in iter(lambda:stream.read(1024*1024),b""):digest.update(chunk)
 return digest.hexdigest()

def _download_public(url:str,dest:Path,max_bytes:int=1_500_000_000):
 _validate_public_https(url)
 req=urllib.request.Request(url,headers={"User-Agent":"MultiGames-Launcher/0.5","Accept":"*/*"})
 try:
  opener=urllib.request.build_opener(_PublicRedirect())
  with opener.open(req,timeout=45) as response:
   _validate_public_https(response.geturl())
   length=response.headers.get("Content-Length")
   if length and int(length)>max_bytes:raise HTTPException(413,"Arquivo excede o limite de 1,5 GB.")
   total=0
   with dest.open("wb") as out:
    while True:
     chunk=response.read(1024*1024)
     if not chunk:break
     total+=len(chunk)
     if total>max_bytes:raise HTTPException(413,"Arquivo excede o limite de 1,5 GB.")
     out.write(chunk)
  if total==0:raise HTTPException(400,"O link retornou um arquivo vazio.")
  return total
 except HTTPException:raise
 except Exception as e:raise HTTPException(502,"Falha ao baixar o link informado: "+str(e))

@app.post("/api/homebrew/download-url")
def download_rom_url(req:UrlDownload):
 if sys.platform!="win32":raise HTTPException(400,"Download e configuração local disponíveis no Companion Windows.")
 _validate_public_https(req.url)
 parsed=urllib.parse.urlparse(req.url)
 filename=Path(urllib.parse.unquote(parsed.path)).name or "download"
 ext=Path(filename).suffix.lower()
 slug=re.sub(r"[^A-Za-z0-9_.-]+","-",Path(filename).stem or req.title or "rom")[:70] or "rom"
 game_id="url-"+hashlib.sha256(req.url.encode()).hexdigest()[:14]
 folder=LIBRARY/game_id;folder.mkdir(parents=True,exist_ok=True)
 archive=folder/filename
 size=_download_public(req.url,archive)
 digest=_sha256_file(archive)
 launch_file=archive
 if ext==".zip":
  safe_extract(archive,folder)
  manifest=MANIFESTS.get("consoles",{}).get(req.console,{})
  allowed=set(manifest.get("extensions",[]))
  candidates=[p for p in folder.rglob("*") if p.is_file() and p!=archive and (not allowed or p.suffix.lower() in allowed)]
  candidates.sort(key=lambda p:(p.suffix.lower() not in allowed, len(p.parts), p.name.lower()))
  if len(candidates)==1:launch_file=candidates[0]
  elif candidates:launch_file=None
 elif ext not in set(MANIFESTS.get("consoles",{}).get(req.console,{}).get("extensions",[])):
  # Preserve unknown extensions for user-selected ports/homebrew packages.
  launch_file=archive
 game={"id":game_id,"title":req.title or slug,"consoleId":req.console,"file":str(launch_file or folder),"install_dir":str(folder),"type":"rom" if launch_file and launch_file.suffix.lower()!=".exe" else ("native" if launch_file else "needs_configuration"),"executable":str(launch_file) if launch_file and launch_file.suffix.lower()==".exe" else None,"emulator_id":req.emulator_id,"source_url":req.url,"sha256":digest,"download_bytes":size,"installed":True,"needs_configuration":launch_file is None}
 items=[g for g in games() if g.get("id")!=game_id]+[game];write_json(GAME_FILE,items)
 return {"ok":True,"game":game,"sha256":digest,"bytes":size,"message":"Download concluído e jogo registrado na biblioteca." if launch_file else "Download e extração concluídos. Há mais de um arquivo compatível; escolha o arquivo principal para configurar.","needs_configuration":launch_file is None,"folder":str(folder)}

class ConfigureGame(BaseModel):
 game_id:str; launch_file:str; emulator_id:Optional[str]=None; native:bool=False
@app.post("/api/games/configure")
def configure_game(req:ConfigureGame):
 items=games();g=next((x for x in items if x.get("id")==req.game_id),None)
 if not g:raise HTTPException(404,"Jogo não encontrado.")
 target=Path(req.launch_file).resolve()
 base=Path(g.get("install_dir",g.get("file",""))).resolve()
 if base.is_file():base=base.parent
 if base not in target.parents and target!=base:raise HTTPException(400,"Arquivo de inicialização deve estar dentro da pasta instalada.")
 if not target.is_file():raise HTTPException(404,"Arquivo de inicialização não encontrado.")
 g["file"]=str(target);g["type"]="native" if req.native or target.suffix.lower()==".exe" else "rom";g["executable"]=str(target) if g["type"]=="native" else None;g["emulator_id"]=req.emulator_id;write_json(GAME_FILE,items)
 return {"ok":True,"game":g}
@app.get("/api/catalog/homebrew")
def homebrew_sources():
 return {"items":[{"name":"GitHub Topics — homebrew","url":"https://github.com/topics/homebrew","kind":"Busca dinâmica de projetos","note":"O launcher pesquisa repositórios e verifica licenças declaradas."},{"name":"itch.io NES ROM","url":"https://itch.io/games/tag-nes-rom","kind":"Publicação independente","note":"Verifique licença e permissão de cada autor."},{"name":"PDRoms","url":"https://pdroms.de/","kind":"Arquivo homebrew","note":"Nem todos os envios possuem direitos de distribuição confirmados."},{"name":"SMS Power!","url":"https://www.smspower.org/","kind":"Homebrew Sega","note":"Verifique os termos de cada release."}]}
