import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BRIEF_DIR = ROOT / "dataset" / "campaign_briefs"

def load_briefs():
    briefs = {}

    for path in sorted(BRIEF_DIR.glob("*.md")):
        content = path.read_text(encoding="utf-8")

        match = re.search(
            r"\*\*Campaign ID\*\*\s+`([^`]+)`",
            content
        )

        if not match:
            raise ValueError(
                f"Campaign ID missing from brief: {path.name}"
            )

        campaign_id = match.group(1)

        if campaign_id in briefs:
            raise ValueError(
                f"Duplicate brief for {campaign_id}"
            )

        briefs[campaign_id] = {
            "path": path,
            "content": content,
        }

    return briefs


def get_brief(campaign_id, briefs=None):
    if briefs is None:
        briefs = load_briefs()

    if campaign_id not in briefs:
        raise KeyError(
            f"No campaign brief found for {campaign_id}"
        )

    return briefs[campaign_id]["content"]
