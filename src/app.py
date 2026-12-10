
import logging
import os
import secrets
import subprocess
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent.parent
BACKUP_DIR = BASE_DIR / "data" / "backups"
LOG_DIR = BASE_DIR / "logs"

BACKUP_DIR.mkdir(parents=True, exist_ok=True)
LOG_DIR.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    filename=LOG_DIR / "lab8.log",
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)

app = FastAPI(
    title="Network Device Backup API",
    description="API for managing Cisco IOS XE configuration backups",
    version="1.0.0",
)


class BackupRequest(BaseModel):
    targets: list[Literal["cat8k", "cat9k"]] = Field(
        default=["cat8k", "cat9k"]
    )


@app.get("/")
def root():
    return {"message": "Network Device Backup API is running"}


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.post("/joke")
def joke(webhook_token: str | None = Header(default=None, alias="X-Webhook-Token")):
    expected_token = os.getenv("WEBHOOK_TOKEN")
    if not expected_token or not webhook_token or not secrets.compare_digest(webhook_token, expected_token):
        raise HTTPException(status_code=401, detail="Invalid webhook token")
    return {"joke": "Why do routers make good comedians? They always have a great connection."}


@app.post("/backup/ansible")
def backup_ansible(
    request: BackupRequest,
    webhook_token: str | None = Header(default=None, alias="X-Webhook-Token"),
):
    expected_token = os.getenv("WEBHOOK_TOKEN")

    if not expected_token:
        raise HTTPException(
            status_code=500,
            detail="Webhook token is not configured",
        )

    if not webhook_token or not secrets.compare_digest(
        webhook_token, expected_token
    ):
        raise HTTPException(status_code=401, detail="Invalid webhook token")

    if not request.targets:
        raise HTTPException(status_code=400, detail="At least one target is required")

    logging.info("BACKUP_CALLED targets=%s", request.targets)

    command = [
        "ansible-playbook",
        "-i",
        str(BASE_DIR / "inventories" / "inventory.yml"),
        str(BASE_DIR / "playbooks" / "backup.yml"),
        "--limit",
        ",".join(request.targets),
    ]

    try:
        result = subprocess.run(
            command,
            cwd=BASE_DIR,
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise HTTPException(status_code=504, detail="Backup timed out")
    except FileNotFoundError:
        raise HTTPException(
            status_code=500,
            detail="Ansible executable was not found",
        )

    if result.returncode != 0:
        logging.error("Ansible backup failed: %s", result.stderr[-4000:])
        raise HTTPException(
            status_code=500,
            detail="Ansible backup failed",
        )

    saved_files = [
        str(BACKUP_DIR / f"{target}_running_config.txt")
        for target in request.targets
        if (BACKUP_DIR / f"{target}_running_config.txt").is_file()
    ]

    logging.info("BACKUP_FILES_SAVED files=%s", saved_files)

    return {
        "status": "success",
        "targets": request.targets,
        "saved_files": saved_files,
        "ansible_output": result.stdout,
    }
