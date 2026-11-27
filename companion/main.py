from __future__ import annotations
import json, os, re, shutil, subprocess, sys
from pathlib import Path
from typing import Optional
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent
DATA = Path(os.getenv("MULTIGAMES_DATA", Path.home() / "AppData/Local/MultiGames"))
DATA.mkdir(parents=True, exist_ok=True)
PROFILE_FILE = DATA / "emulators.json"
GAME_FILE = DATA / "games.json"
CATALOG = json.loads((ROOT / "catalog.json").read_text(encoding="utf-8"))
app = FastAPI(title="MultiGames Windows Companion", version="0.2.0")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173","http://127.0.0.1:5173"], allow_methods=["*"], allow_headers=["*"])

class Profile(BaseModel):
    id: str
    name: str
    platform: str
    core: str = ""
    executable: str
    args: str = "{rom}"

class LaunchRequest(BaseModel):
    game_path: str
    platform: str
    emulator_id: Optional[str] = None

class InstallRequest(BaseModel):
    emulator_id: str

def read_json(path: Path, default):
    try: return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError): return default

def write_json(path: Path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

def known_executables():
    local = Path(os.getenv("LOCALAPPDATA", Path.home() / "AppData/Local"))
    program = Path(os.getenv("ProgramFiles", "C:/Program Files"))
    x86 = Path(os.getenv("ProgramFiles(x86)", "C:/Program Files (x86)"))
    candidates = {
      "retroarch":[local/"Programs/RetroArch/retroarch.exe", program/"RetroArch/retroarch.exe", x86/"RetroArch/retroarch.exe"],
      "duckstation":[local/"Programs/DuckStation/duckstation-qt-x64-ReleaseLTCG.exe", program/"DuckStation/duckstation-qt-x64-ReleaseLTCG.exe", program/"DuckStation/duckstation.exe"],
      "pcsx2":[local/"Programs/PCSX2/pcsx2-qt.exe", program/"PCSX2/pcsx2-qt.exe"],
      "ppsspp":[program/"PPSSPP/PPSSPPWindows64.exe", local/"Programs/PPSSPP/PPSSPPWindows64.exe"],
      "dolphin":[program/"Dolphin/Dolphin.exe", local/"Programs/Dolphin/Dolphin.exe"],
      "rpcs3":[program/"RPCS3/rpcs3.exe", local/"Programs/RPCS3/rpcs3.exe"],
      "mame":[program/"MAME/mame.exe", x86/"MAME/mame.exe"]
    }
    return candidates

def detect_installed():
    found=[]
    for item in CATALOG:
        exe=next((p for p in known_executables().get(item["id"],[]) if p.is_file()), None)
        if exe:
            found.append({"id":item["id"],"name":item["name"],"platform":", ".join(item["platforms"]),"core":"","executable":str(exe),"args":item["args"],"detected":True})
    # Include profiles manually configured by the user if their executable still exists.
    for p in read_json(PROFILE_FILE, []):
        if p.get("executable") and Path(p["executable"]).is_file() and not any(x["executable"].lower()==p["executable"].lower() for x in found):
            p["detected"]=True; found.append(p)
    return found

@app.get("/api/health")
def health(): return {"ok":True,"platform":sys.platform,"version":"0.2.0","data_dir":str(DATA)}

@app.get("/api/emulators/detect")
def detect(): return {"items":detect_installed()}

@app.get("/api/emulators/catalog")
def catalog():
    installed={x["id"] for x in detect_installed()}
    return {"items":[{**x,"installed":x["id"] in installed} for x in CATALOG]}

@app.get("/api/emulators/profiles")
def profiles(): return {"items":read_json(PROFILE_FILE, [])}

@app.post("/api/emulators/profiles")
def save_profile(profile: Profile):
    if not Path(profile.executable).is_file(): raise HTTPException(400,"Executável não encontrado.")
    items=read_json(PROFILE_FILE, [])
    items=[x for x in items if x.get("id") != profile.id] + [profile.model_dump()]
    write_json(PROFILE_FILE,items)
    return {"ok":True,"items":items}

@app.delete("/api/emulators/profiles/{profile_id}")
def delete_profile(profile_id: str):
    items=[x for x in read_json(PROFILE_FILE,[]) if x.get("id") != profile_id]
    write_json(PROFILE_FILE,items); return {"ok":True,"items":items}

@app.post("/api/emulators/install")
def install_emulator(req: InstallRequest):
    item=next((x for x in CATALOG if x["id"]==req.emulator_id),None)
    if not item: raise HTTPException(404,"Emulador não encontrado no catálogo.")
    if sys.platform != "win32": raise HTTPException(400,"Instalação automática disponível apenas no Windows.")
    winget=shutil.which("winget")
    if not winget: raise HTTPException(400,"winget não encontrado. Instale/atualize o App Installer da Microsoft.")
    # Explicit user action in the UI starts winget; no silent install flags are used.
    result=subprocess.run([winget,"install","--id",item["winget_id"].strip(),"--exact","--source","winget"],capture_output=True,text=True,timeout=1800)
    if result.returncode: raise HTTPException(500,(result.stderr or result.stdout or "Falha no winget")[-1800:])
    return {"ok":True,"message":item["name"]+" instalado. Execute novamente a detecção."}

@app.post("/api/games/launch")
def launch(req: LaunchRequest):
    game=Path(req.game_path).expanduser().resolve()
    if not game.is_file(): raise HTTPException(404,"Arquivo do jogo não encontrado.")
    candidates=detect_installed()+read_json(PROFILE_FILE,[])
    emu=next((x for x in candidates if x.get("id")==req.emulator_id),None) if req.emulator_id else next((x for x in candidates if req.platform.lower() in (x.get("platform","").lower())),None)
    if not emu: raise HTTPException(400,"Nenhum perfil compatível encontrado. Associe um emulador à plataforma.")
    exe=Path(emu.get("executable",""))
    if not exe.is_file(): raise HTTPException(400,"Executável do emulador não existe.")
    # Arguments are tokenized; no shell is used. {rom} and {core} are substituted.
    import shlex
    try: args=shlex.split(emu.get("args","{rom}"),posix=False)
    except ValueError: raise HTTPException(400,"Argumentos inválidos no perfil.")
    args=[a.replace("{rom}",str(game)).replace("{core}",emu.get("core","")) for a in args]
    if not any(str(game) in a for a in args): args.append(str(game))
    subprocess.Popen([str(exe),*args],cwd=str(exe.parent),shell=False)
    return {"ok":True,"message":"Jogo iniciado pelo emulador configurado."}

@app.get("/api/catalog/homebrew")
def homebrew():
    # Discovery links only. Individual project licenses and download permissions must be checked.
    return {"items":[
      {"name":"PDRoms","kind":"Homebrew multi-sistema","url":"https://pdroms.de/","note":"Verificar licença/autor em cada projeto; o próprio site alerta sobre envios de terceiros."},
      {"name":"itch.io — NES ROM","kind":"Jogos independentes e homebrew","url":"https://itch.io/games/tag-nes-rom","note":"Publicação pelos criadores; conferir termos e arquivos de cada página."},
      {"name":"SMS Power!","kind":"Homebrew e demos Sega","url":"https://www.smspower.org/","note":"Conferir autoria e condições de cada lançamento."},
      {"name":"AtariAge","kind":"Homebrew Atari","url":"https://www.atariage.com/","note":"Distinguir homebrew original de hacks e reproduções."},
      {"name":"MAME — ROMs autorizadas","kind":"Arcade selecionado","url":"https://www.mamedev.org/roms/","note":"Somente a seleção expressamente disponibilizada; não é uma coleção geral de ROMs comerciais."}
    ]}
