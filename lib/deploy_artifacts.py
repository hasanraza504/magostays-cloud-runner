"""Select deploy outputs and match the deployed agent's source fingerprint."""
import hashlib,tarfile
from pathlib import PurePosixPath
def agent_fingerprint(archive):
 digest=hashlib.sha256()
 with tarfile.open(archive) as tar:
  members=[]
  for member in tar.getmembers():
   path=PurePosixPath(member.name)
   wanted=member.name in ("package.json","package-lock.json") or any(member.name.startswith(prefix+"/") for prefix in ("services/onboarding-agent","packages/onboarding-contract"))
   if wanted and member.isfile() and not any(part in ("node_modules",".git","dist",".cache") for part in path.parts):
    members.append(member)
  for member in sorted(members,key=lambda m:PurePosixPath(m.name)):
   digest.update(member.name.encode()+b"\0");digest.update(tar.extractfile(member).read()+b"\0")
 return digest.hexdigest()
def deploy_outputs(primary,agent=False,sandbox=False):
 outputs=[primary]
 if agent:
  outputs.append("oba-deps.tgz")
  if sandbox:outputs.append("oba-sandbox.tar.gz")
 return outputs
