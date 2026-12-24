import anyio
from fastapi import APIRouter, HTTPException, Request
from .. import config
from ..schemas import DeviceClaimRequest
from ..services import devices as devices_svc
from sysaware.infrastructure import discovery, store

router = APIRouter(prefix="/api/devices")
LOOPBACK = {"127.0.0.1", "localhost", "::1"}

@router.get("")
def list_devices():
    return {"status": "success", "devices": store.list_devices()}

@router.post("/code")
def create_code(request: Request):
    if config.SYSAWARE_BIND.strip().lower() in LOOPBACK:
        raise HTTPException(status_code=409, detail="The server only accepts connections from this computer. Restart it with SYSAWARE_BIND=0.0.0.0 and an API key to add devices.")
    base = str(request.base_url).rstrip("/")
    if request.url.hostname in LOOPBACK:
        address = discovery._pick_lan_ipv4()
        if not address:
            raise HTTPException(status_code=409, detail="This computer is not connected to a network.")
        if config.SYSAWARE_HTTPS:
            base = f"https://{address}:{config.HTTPS_PORT}"
        else:
            base = f"http://{address}:{request.scope['server'][1]}"
    # Browsers never send the part after "#", so the code stays out of server logs.
    return {"status": "success", "url": f"{base}/pair#{devices_svc.create_code()}", "expires_in": devices_svc.CODE_SECONDS}

@router.post("/claim")
async def claim(req: DeviceClaimRequest):
    # Checked on the event loop, so two requests cannot use the same code.
    if not devices_svc.use_code(req.code):
        raise HTTPException(status_code=400, detail="This code was already used or has expired.")
    token = await anyio.to_thread.run_sync(devices_svc.add_device, req.name.strip() or "Device")
    return {"status": "success", "token": token}

@router.delete("/{device_id}")
def remove_device(device_id: int):
    if not store.remove_device(device_id):
        raise HTTPException(status_code=404, detail="Device not found.")
    return {"status": "success"}
