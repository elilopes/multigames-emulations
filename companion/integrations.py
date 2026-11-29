from __future__ import annotations
import os, sys, json, threading, time, urllib.parse, urllib.request, webbrowser
from pathlib import Path
from typing import Optional
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router=APIRouter(prefix="/api/integrations",tags=["integrations"])
DATA=Path(os.getenv("MULTIGAMES_DATA",Path.home()/"AppData/Local/MultiGames"))
DATA.mkdir(parents=True,exist_ok=True)
CONFIG=DATA/"integrations.json"
LOCK=threading.RLock()
RPC=None
RPC_THREAD=None
OBS=None
OBS_LOCK=threading.RLock()
PLATFORMS={
 "discord":{"name":"Discord Rich Presence","url":"https://discord.com/app","kind":"rpc"},
 "obs":{"name":"OBS Studio","url":"https://obsproject.com/","kind":"websocket"},
 "steam":{"name":"Steam","url":"https://store.steampowered.com/","kind":"launcher"},
 "parsec":{"name":"Parsec","url":"https://parsec.app/","kind":"launcher"},
 "sunshine":{"name":"Sunshine","url":"https://github.com/LizardByte/Sunshine","kind":"launcher"},
 "moonlight":{"name":"Moonlight","url":"https://moonlight-stream.org/","kind":"launcher"},
 "meet":{"name":"Google Meet","url":"https://meet.google.com/","kind":"oauth"},
 "twitch":{"name":"Twitch","url":"https://www.twitch.tv/","kind":"oauth"},
 "youtube":{"name":"YouTube Studio","url":"https://studio.youtube.com/","kind":"oauth"},
 "retroachievements":{"name":"RetroAchievements","url":"https://retroachievements.org/","kind":"api"}
}
def _config():
 try:return json.loads(CONFIG.read_text(encoding="utf-8"))
 except Exception:return {}
def _save_config(data):CONFIG.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")
def _vault():
 try:
  import keyring
  return keyring
 except Exception:return None
def _put_secret(name,value):
 kr=_vault()
 if not kr:raise HTTPException(503,"Cofre de credenciais indisponível. Instale keyring e configure o Windows Credential Manager.")
 kr.set_password("MultiGames",name,value)
def _get_secret(name):
 kr=_vault()
 return kr.get_password("MultiGames",name) if kr else None
def _delete_secret(name):
 kr=_vault()
 if kr:
  try:kr.delete_password("MultiGames",name)
  except Exception:pass
def _open_url(url):
 if sys.platform=="win32":os.startfile(url)
 else:webbrowser.open(url)
class DiscordConfig(BaseModel):
 application_id:str=Field(min_length=5,max_length=32)
class Presence(BaseModel):
 details:str="Jogando pelo MultiGames"
 state:str=""
 large_image:str=""
 large_text:str=""
class ObsConfig(BaseModel):
 host:str="127.0.0.1"
 port:int=Field(default=4455,ge=1,le=65535)
 password:str=""
class PlatformConfig(BaseModel):
 executable:str=""
 launch_args:list[str]=[]
class LaunchPlatform(BaseModel):
 platform:str
 url:Optional[str]=None
class RetroConfig(BaseModel):
 username:str
 api_key:str
@router.get("/catalog")
def integrations_catalog():
 cfg=_config()
 return {"items":[{"id":k,"name":v["name"],"url":v["url"],"kind":v["kind"],"configured":bool(cfg.get(k,{}).get("configured") or (k in ("steam","parsec","sunshine","moonlight") and cfg.get(k,{}).get("executable")))} for k,v in PLATFORMS.items()]}
@router.get("/status")
def integration_status():
 cfg=_config()
 discord="connected" if RPC is not None else ("configured" if cfg.get("discord",{}).get("application_id") else "not_configured")
 obs="connected" if OBS is not None else ("configured" if cfg.get("obs",{}).get("host") else "not_configured")
 return {"items":{"discord":{"status":discord},"obs":{"status":obs},"steam":{"status":"configured" if cfg.get("steam",{}).get("executable") else "available"},"parsec":{"status":"configured" if cfg.get("parsec",{}).get("executable") else "available"},"sunshine":{"status":"configured" if cfg.get("sunshine",{}).get("executable") else "available"},"moonlight":{"status":"configured" if cfg.get("moonlight",{}).get("executable") else "available"},"meet":{"status":"connected" if _get_secret("google_oauth_tokens") else ("configured" if cfg.get("oauth",{}).get("google",{}).get("client_id") else "available")},"twitch":{"status":"connected" if _get_secret("twitch_oauth_tokens") else ("configured" if cfg.get("oauth",{}).get("twitch",{}).get("client_id") else "available")},"youtube":{"status":"connected" if _get_secret("google_oauth_tokens") else ("configured" if cfg.get("oauth",{}).get("google",{}).get("client_id") else "available")},"retroachievements":{"status":"configured" if _get_secret("retroachievements_api_key") else "available"}}}
@router.post("/discord/configure")
def discord_configure(req:DiscordConfig):
 cfg=_config();cfg["discord"]={"application_id":req.application_id,"configured":True};_save_config(cfg)
 return {"ok":True,"message":"Application ID salvo. Conecte o aplicativo Discord desktop para iniciar a Rich Presence."}
@router.post("/discord/connect")
def discord_connect():
 global RPC
 cfg=_config().get("discord",{});app_id=cfg.get("application_id")
 if not app_id:raise HTTPException(400,"Configure o Discord Application ID primeiro.")
 try:
  from pypresence import Presence as DiscordPresence
  client=DiscordPresence(app_id);client.connect()
  with LOCK:RPC=client
  return {"ok":True,"status":"connected","message":"Discord Rich Presence conectado."}
 except ImportError:raise HTTPException(503,"Dependência pypresence ausente. Atualize o Companion com requirements.txt.")
 except Exception as e:raise HTTPException(502,"Não foi possível conectar ao Discord desktop: "+str(e))
@router.post("/discord/presence")
def discord_presence(req:Presence):
 if RPC is None:raise HTTPException(409,"Discord Rich Presence não está conectado.")
 try:
  args={"details":req.details[:128],"state":req.state[:128]}
  if req.large_image:args["large_image"]=req.large_image[:256]
  if req.large_text:args["large_text"]=req.large_text[:128]
  RPC.update(**args)
  return {"ok":True,"message":"Rich Presence atualizada."}
 except Exception as e:raise HTTPException(502,"Falha ao atualizar Rich Presence: "+str(e))
@router.post("/discord/disconnect")
def discord_disconnect():
 global RPC
 with LOCK:
  if RPC:
   try:RPC.clear();RPC.close()
   except Exception:pass
   RPC=None
 return {"ok":True}
@router.post("/obs/configure")
def obs_configure(req:ObsConfig):
 cfg=_config();cfg["obs"]={"host":req.host,"port":req.port};_save_config(cfg)
 if req.password:_put_secret("obs_password",req.password)
 return {"ok":True,"message":"Configuração do OBS salva. A senha foi enviada ao cofre do sistema."}
@router.post("/obs/connect")
def obs_connect():
 global OBS
 cfg=_config().get("obs",{})
 if not cfg:raise HTTPException(400,"Configure o endereço e a porta do OBS primeiro.")
 try:
  import obsws_python as obs
  client=obs.ReqClient(host=cfg.get("host","127.0.0.1"),port=cfg.get("port",4455),password=_get_secret("obs_password") or "",timeout=3)
  client.get_version()
  with OBS_LOCK:OBS=client
  return {"ok":True,"status":"connected","message":"OBS WebSocket conectado."}
 except ImportError:raise HTTPException(503,"Dependência obsws-python ausente. Atualize o Companion.")
 except Exception as e:raise HTTPException(502,"Falha ao conectar ao OBS: "+str(e))
@router.get("/obs/scenes")
def obs_scenes():
 if OBS is None:raise HTTPException(409,"OBS não conectado.")
 try:
  data=OBS.get_scene_list()
  return {"items":[{"name":x.get("sceneName")} for x in data.scenes],"current":data.current_program_scene_name}
 except Exception as e:raise HTTPException(502,"Falha ao consultar cenas: "+str(e))
@router.post("/obs/action/{action}")
def obs_action(action:str):
 if OBS is None:raise HTTPException(409,"OBS não conectado.")
 try:
  if action=="start-recording":OBS.start_record()
  elif action=="stop-recording":OBS.stop_record()
  elif action=="start-stream":OBS.start_stream()
  elif action=="stop-stream":OBS.stop_stream()
  else:raise HTTPException(404,"Ação OBS desconhecida.")
  return {"ok":True,"message":"Comando enviado ao OBS."}
 except HTTPException:raise
 except Exception as e:raise HTTPException(502,"Comando OBS falhou: "+str(e))
class SceneRequest(BaseModel):
 scene_name:str
@router.post("/obs/scene")
def obs_scene(req:SceneRequest):
 if OBS is None:raise HTTPException(409,"OBS não conectado.")
 try:OBS.set_current_program_scene(req.scene_name);return {"ok":True}
 except Exception as e:raise HTTPException(502,"Não foi possível trocar a cena: "+str(e))
@router.post("/{platform}/configure")
def configure_platform(platform:str,req:PlatformConfig):
 if platform not in ("steam","parsec","sunshine","moonlight"):raise HTTPException(404,"Plataforma sem configuração de executável.")
 if req.executable and not Path(req.executable).is_file():raise HTTPException(400,"Executável não encontrado neste Windows.")
 cfg=_config();cfg[platform]={"executable":req.executable,"launch_args":req.launch_args};_save_config(cfg)
 return {"ok":True}
@router.post("/launch")
def launch_platform(req:LaunchPlatform):
 if req.platform not in PLATFORMS:raise HTTPException(404,"Integração desconhecida.")
 if req.url:
  parsed=urllib.parse.urlparse(req.url)
  if parsed.scheme!="https" or not parsed.hostname:raise HTTPException(400,"URL externa HTTPS inválida.")
  _open_url(req.url);return {"ok":True,"mode":"web"}
 platform=req.platform;cfg=_config().get(platform,{})
 exe=cfg.get("executable")
 if exe and Path(exe).is_file():
  import subprocess
  subprocess.Popen([exe,*cfg.get("launch_args",[])],cwd=str(Path(exe).parent),shell=False)
  return {"ok":True,"mode":"application"}
 _open_url(PLATFORMS[platform]["url"])
 return {"ok":True,"mode":"web","message":"Página oficial aberta. Configure o executável para abrir o aplicativo nativo."}
@router.post("/retroachievements/configure")
def retro_configure(req:RetroConfig):
 cfg=_config();cfg["retroachievements"]={"username":req.username,"configured":True};_save_config(cfg);_put_secret("retroachievements_api_key",req.api_key)
 return {"ok":True,"message":"Credenciais guardadas no cofre do sistema."}
@router.get("/retroachievements/profile")
def retro_profile():
 cfg=_config().get("retroachievements",{});key=_get_secret("retroachievements_api_key")
 if not key or not cfg.get("username"):raise HTTPException(400,"Configure usuário e API key do RetroAchievements.")
 query=urllib.parse.urlencode({"u":cfg["username"],"y":key})
 url="https://retroachievements.org/API/API_GetUserSummary.php?"+query
 try:
  with urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":"MultiGames/1.0"}),timeout=15) as response:data=json.loads(response.read())
  return {"profile":data}
 except Exception as e:raise HTTPException(502,"Falha ao consultar RetroAchievements: "+str(e))

def set_game_presence(metadata):
 """Best-effort Rich Presence update for a newly launched MultiGames session."""
 global RPC
 if RPC is None:return False
 title=str(metadata.get("game_title") or metadata.get("runner_name") or "Jogo em execução")
 platform=str(metadata.get("platform") or "MultiGames")
 try:
  RPC.update(details=title[:128],state=("MultiGames · "+platform)[:128],start=int(time.time()))
  return True
 except Exception:
  return False
