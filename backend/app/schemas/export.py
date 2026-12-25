from typing import Literal

from pydantic import BaseModel


class ExportRequest(BaseModel):
    format: Literal["CSV", "JSON"] = "CSV"
    classification: Literal["", "VALID", "CORRECTED", "QUARANTINED", "REJECTED"] = ""
