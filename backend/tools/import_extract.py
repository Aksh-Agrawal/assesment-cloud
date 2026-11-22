"""Child extraction process: bounded files/time, optional POSIX resource limits."""

import json
import sys
from pathlib import Path

from backend.app.services.document_import import ImportFailure, extract


def main():
    if sys.platform != "win32":
        import resource

        resource.setrlimit(resource.RLIMIT_CPU, (90, 90))
        resource.setrlimit(resource.RLIMIT_AS, (1024**3, 1024**3))
        resource.setrlimit(resource.RLIMIT_FSIZE, (24 * 1024**2, 24 * 1024**2))
    source, name, mapping, output = sys.argv[1:]
    try:
        result = {"result": extract(name, Path(source).read_bytes(), json.loads(mapping))}
    except ImportFailure as error:
        result = {"error_code": error.code, "error_message": error.message}
    except Exception:
        result = {
            "error_code": "PROCESSING_FAILED",
            "error_message": "This document could not be processed. Retry, correct a draft, or save the source as a resource.",
        }
    Path(output).write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
