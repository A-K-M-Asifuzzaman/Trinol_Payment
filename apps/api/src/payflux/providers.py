import re
from dataclasses import dataclass
from enum import StrEnum


class Provider(StrEnum):
    BKASH = "BKASH"
    NAGAD = "NAGAD"
    ROCKET = "ROCKET"
    UPAY = "UPAY"


@dataclass(frozen=True)
class ProviderCapabilities:
    supports_device_confirmation: bool = True
    supports_official_api: bool = False
    supports_refund: bool = False
    supports_query: bool = False
    supports_qr: bool = False
    supports_dynamic_checkout: bool = False


PROVIDERS = {provider: ProviderCapabilities() for provider in Provider}


def normalize_phone(value: str) -> str:
    value = re.sub(r"[\s()-]", "", value)
    if value.startswith("+880"):
        value = value[1:]
    elif value.startswith("00880"):
        value = value[2:]
    elif value.startswith("01"):
        value = "88" + value
    if not re.fullmatch(r"8801[3-9][0-9]{8}", value):
        raise ValueError("Expected a Bangladesh mobile number")
    return value


def mask_phone(value: str) -> str:
    return f"01*****{value[-4:]}"
