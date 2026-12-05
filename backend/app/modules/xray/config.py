import os
from pathlib import Path

MAX_SOURCE_BYTES = 10 * 1024 * 1024
MAX_STORED_BYTES = 80 * 1024 * 1024
MAX_IMAGE_EDGE = 8192
MAX_IMAGE_PIXELS = 16_777_216
MAX_CONCURRENT_STAGING = 2
MAX_PNG_METADATA_CHUNK_BYTES = 1024 * 1024
MAX_PNG_METADATA_BYTES = 4 * 1024 * 1024


class XrayConfigurationError(ValueError):
    """An invalid private X-ray storage setting."""


def load_xray_storage_root() -> Path:
    """Load the configured root. The storage layer verifies permissions and links."""
    root = Path(os.environ.get("X_RAY_STORAGE_ROOT", ""))
    if not root.is_absolute() or root.parent == root or ".." in root.parts:
        raise XrayConfigurationError("Invalid X-ray storage root.")

    pdf_setting = os.environ.get("MEDICAL_RECORD_STORAGE_ROOT")
    if pdf_setting:
        try:
            xray_path = root.resolve()
            pdf_path = Path(pdf_setting).resolve()
        except (OSError, RuntimeError):
            raise XrayConfigurationError("Invalid X-ray storage root.") from None
        if xray_path.is_relative_to(pdf_path) or pdf_path.is_relative_to(xray_path):
            raise XrayConfigurationError(
                "X-ray and PDF storage roots must be separate."
            )
    return root
