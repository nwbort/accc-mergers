"""Whether the site serves its PDFs from R2, read from wrangler.toml.

On its own, and standard library only, because check-deploy-assets.yml runs
without installing scripts/requirements.txt.
"""

import tomllib
from pathlib import Path
from typing import Optional

from scripts.paths import REPO_ROOT

#: The binding the Pages Function reads PDFs through. Must match ``env.PDFS`` in
#: functions/mergers/[matter]/[[path]].js and the grep in scripts/build.sh.
BINDING = "PDFS"


def bound_bucket(root: Path = REPO_ROOT) -> Optional[str]:
    """The bucket wrangler.toml binds as ``PDFS``, or None if it binds none.

    This is the one switch for serving PDFs from R2: scripts/build.sh,
    scripts/check_deploy_assets.py and scripts/sync_pdfs_r2.py all follow it.
    """
    try:
        config = tomllib.loads((root / "wrangler.toml").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    for bucket in config.get("r2_buckets", []):
        if bucket.get("binding") == BINDING:
            return bucket.get("bucket_name")
    return None
