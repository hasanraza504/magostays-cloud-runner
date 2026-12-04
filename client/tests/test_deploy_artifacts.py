import importlib.util,io,tempfile,tarfile,unittest
from pathlib import Path
P=Path(__file__).resolve().parents[2]/"lib"/"deploy_artifacts.py"
spec=importlib.util.spec_from_file_location("deploy_artifacts",P);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class DeployArtifactTests(unittest.TestCase):
 def test_backend_only_does_not_request_agent_or_sandbox(self):
  self.assertEqual(m.deploy_outputs("backend-deps.tgz"),["backend-deps.tgz"])
 def test_agent_and_sandbox_are_requested_only_when_needed(self):
  self.assertEqual(m.deploy_outputs("backend-deps.tgz",True),["backend-deps.tgz","oba-deps.tgz"])
  self.assertEqual(len(m.deploy_outputs("backend-deps.tgz",True,True)),3)
 def fingerprint(self,files):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"source.tar"
   with tarfile.open(p,"w") as t:
    for name,data in files.items():
     v=data.encode();info=tarfile.TarInfo(name);info.size=len(v);t.addfile(info,io.BytesIO(v))
   return m.agent_fingerprint(p)
 def test_fingerprint_uses_deployed_path_component_order(self):
  import hashlib
  files={"services/onboarding-agent/src/config/a.ts":"first","services/onboarding-agent/src/config.ts":"second"}
  h=hashlib.sha256()
  for name in sorted(files,key=Path):
   h.update(name.encode()+b"\0");h.update(files[name].encode()+b"\0")
  self.assertEqual(self.fingerprint(files),h.hexdigest())
 def test_business_changes_do_not_rebuild_unchanged_agent(self):
  a={"services/onboarding-agent/src/main.ts":"agent","packages/onboarding-contract/a.ts":"contract","package-lock.json":"deps"}
  self.assertEqual(self.fingerprint(a),self.fingerprint({**a,"packages/services/src/business.ts":"changed","services/onboarding-agent/node_modules/a":"ignore"}))
 def test_agent_contract_and_dependency_changes_require_new_artifact(self):
  a={"services/onboarding-agent/src/main.ts":"agent","packages/onboarding-contract/a.ts":"contract","package-lock.json":"deps"}
  for path in a:
   self.assertNotEqual(self.fingerprint(a),self.fingerprint({**a,path:"changed"}))
if __name__=="__main__":unittest.main()
