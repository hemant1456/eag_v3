from schemas import Artifact
import hashlib
from pathlib import Path
def put(blob,content_type,source, descriptor):
    artifact_id = f'art:{hashlib.sha256(blob).hexdigest()[:16]}'
    with open(f'./state/artifacts/{artifact_id}.bin','wb') as f:
        f.write(blob)
    new_artifact= Artifact(
        id = artifact_id,
        content_type = content_type,
        size_bytes=len(blob),
        source = source,
        descriptor = descriptor
    )
    with open(f'./state/artifacts/{artifact_id}.json','w') as f:
        f.write(new_artifact.model_dump_json())
    return artifact_id

def get_bytes(artifact_id: str):
    with open(f'./state/artifacts/{artifact_id}.bin','rb') as f:
        data = f.read()
    return data

def exists(artifact_id:str):
    return Path(f"./state/artifacts/{artifact_id}.bin").exists()