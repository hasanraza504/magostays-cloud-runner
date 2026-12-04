"""Package reports plus only the outputs requested by the cloud-run caller."""
import json,sys,tarfile
from pathlib import Path,PurePosixPath
REPORTS=("meta.json","jest.json","vitest.json","tsc.txt")
def pack(output,archive,requested):
 output=Path(output).resolve()
 chosen={output/name for name in REPORTS if (output/name).is_file()}
 if requested is None:
  chosen.update(output.iterdir())
 else:
  if not isinstance(requested,list) or any(not isinstance(p,str) or not p for p in requested):
   raise ValueError("Outputs must be a JSON list of relative paths")
  successful=(output/"meta.json").exists() and json.loads((output/"meta.json").read_text()).get("exit")==0
  for pattern in requested:
   path=PurePosixPath(pattern)
   if path.is_absolute() or ".." in path.parts or "\\" in pattern:
    raise ValueError("Output paths must stay inside OUT")
   matches=list(output.glob(pattern))
   if not matches and successful:raise ValueError("A requested build output is missing")
   chosen.update(matches)
 for path in list(chosen):
  for entry in [path,*path.rglob("*")] if path.is_dir() else [path]:
   if entry.is_symlink() or not entry.resolve().is_relative_to(output):
    raise ValueError("Output symlinks cannot escape or expose other runner files")
 # Parent directories already include descendants.
 chosen={p for p in chosen if not any(parent in chosen for parent in p.parents if parent!=output)}
 with tarfile.open(archive,"w:gz") as tar:
  for path in sorted(chosen):tar.add(path,arcname=str(path.relative_to(output)),recursive=True)
if __name__=="__main__":
 pack(sys.argv[1],sys.argv[2],json.loads(sys.argv[3]) if len(sys.argv)>3 and sys.argv[3] else None)
