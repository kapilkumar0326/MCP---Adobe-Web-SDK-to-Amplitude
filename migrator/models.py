from dataclasses import dataclass


@dataclass
class Call:
    file: str          # which file it was found in
    line: int          # line number
    command: str       # "configure", "sendEvent", "setConsent", ...
    args: dict         # the parsed { ... } object (or None)
    raw_arg: str       # first argument as text if it is not an { ... } object
    start: int         # where the call starts in the file text
    end: int           # where it ends (None if unsure)
    error: str = None  # filled in if parsing failed