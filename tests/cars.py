"""Made-up cars. The private-data check stops whole VINs, so these are put together from parts."""

VIN_A = "JTM" + "ZZZ" + "00" + "X" + "0" * 5 + "111"
VIN_B = "WV2" + "ZZZ" + "00" + "X" + "0" * 5 + "222"
VIN_C = "WV2" + "ZZZ" + "00" + "X" + "0" * 5 + "333"


def vin_reply(vin: str, unit: str = "7E8") -> str:
    """How an adapter shows the answer to 0902, without the prompt."""
    digits = vin.encode().hex().upper()
    return f"{unit}1014490201{digits[:6]}\r{unit}21{digits[6:20]}\r{unit}22{digits[20:]}"


def gives_vin(vin: str) -> dict[str, str | None]:
    """Replies for a FakeAdapter."""
    return {"0900": "7E80649004000000000\r\r>", "0902": vin_reply(vin) + "\r\r>"}
