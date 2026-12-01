from typing import Dict, Optional, Tuple

from launchers import discord, epic, riot, rockstar, steam

INTEGRATIONS = {
    "epic": epic,
    "steam": steam,
    "rockstar": rockstar,
    "riot": riot,
    "discord": discord,
}


def detect(platform: str) -> Optional[str]:
    integration = INTEGRATIONS.get(platform)
    if integration is None:
        raise ValueError(f"Unsupported platform: {platform}")
    return integration.find_executable()


def detect_all() -> Dict[str, Optional[str]]:
    return {key: module.find_executable() for key, module in INTEGRATIONS.items()}


def launch(platform: str) -> Tuple[bool, str]:
    integration = INTEGRATIONS.get(platform)
    if integration is None:
        raise ValueError(f"Unsupported platform: {platform}")
    return integration.launch()
