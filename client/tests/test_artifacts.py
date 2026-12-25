import importlib.util,io,json,tempfile,unittest,tarfile
from importlib.machinery import SourceFileLoader
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
ROOT=Path(__file__).resolve().parents[1]
loader=SourceFileLoader("cloud_artifact_tests",str(ROOT/"cloud-run"))
spec=importlib.util.spec_from_loader(loader.name,loader);cloud=importlib.util.module_from_spec(spec);loader.exec_module(cloud)
class ArtifactTests(unittest.TestCase):
 def test_parallel_transfer_uses_verified_result_and_falls_back_once(self):
  cfg={"harness":"org/harness","gh_user":"ci","key":"test"}
  def download(args,*unused,**kw):
   Path(args[args.index("-D")+1],"result.tgz.age").write_bytes(b"fallback")
   return SimpleNamespace(returncode=0)
  def fetch(r,run,name,temp):
   if verified: Path(temp,"result.tgz.age").write_bytes(b"verified")
   return verified
  for verified in (False,True):
   with mock.patch.object(cloud,"fetch_bundle",side_effect=fetch), mock.patch.object(cloud,"gh",side_effect=download) as gh, mock.patch.object(cloud,"unpack",side_effect=lambda p,*_:self.assertEqual(Path(p).read_bytes(),b"verified" if verified else b"fallback")) as unpack:
    cloud.download_unpack(cfg,1,"result-1","out","result.tgz.age",parallel=True)
    self.assertEqual(gh.call_count,0 if verified else 1)
    unpack.assert_called_once()

 def test_log_download_does_not_use_large_result_path(self):
  def download(args,*unused,**kw):
   Path(args[args.index("-D")+1],"silent-log.tgz.age").write_bytes(b"log")
   return SimpleNamespace(returncode=0)
  with mock.patch.object(cloud,"gh",side_effect=download), mock.patch.object(cloud,"fetch_bundle") as fetch, mock.patch.object(cloud,"unpack"):
   cloud.download_unpack({"harness":"team/runner","gh_user":"ci","key":"test"},1,"log-1","out","silent-log.tgz.age",parallel=True)
   fetch.assert_not_called()

 def test_checks_request_reports_and_builds_can_select_payloads(self):
  self.assertEqual(cloud.outputs_for_run(SimpleNamespace(recipe="jest",artifact=[],reports_only=False)),[])
  self.assertEqual(cloud.outputs_for_run(SimpleNamespace(recipe="cmd",artifact=["backend-deps.tgz"],reports_only=False)),["backend-deps.tgz"])
  self.assertIsNone(cloud.outputs_for_run(SimpleNamespace(recipe="cmd",artifact=[],reports_only=False)))
 def test_success_downloads_only_expected_results(self):
  with tempfile.TemporaryDirectory() as out:
   def result(r,run,name,dest,filename,parallel=False):
    Path(dest).mkdir(parents=True);Path(dest,"meta.json").write_text('{"exit":0}')
   with mock.patch.object(cloud,"download_unpack",side_effect=result) as download:
    cloud.collect_results({},1,out,[1,2])
   self.assertEqual([c.args[2] for c in download.call_args_list],["result-1","result-2"])
 def test_failure_downloads_only_failed_shard_log(self):
  with tempfile.TemporaryDirectory() as out:
   def result(r,run,name,dest,filename,parallel=False):
    Path(dest).mkdir(parents=True)
    if name.startswith("result-"):Path(dest,"meta.json").write_text(json.dumps({"exit":1 if name=="result-2" else 0}))
    else:Path(dest,"log").write_text("synthetic failure")
   with mock.patch.object(cloud,"download_unpack",side_effect=result) as download:
    cloud.collect_results({},1,out,[1,2])
   self.assertEqual([c.args[2] for c in download.call_args_list],["result-1","result-2","silent-log-run-1"])
 def test_one_lost_shard_keeps_the_others_and_nothing_of_an_earlier_run(self):
  with tempfile.TemporaryDirectory() as out:
   for n in (1,2):
    Path(out,f"shard-{n}").mkdir();Path(out,f"shard-{n}","meta.json").write_text(json.dumps({"shard":n,"exit":0}))
   Path(out,"logs").mkdir();Path(out,"logs","silent-log-run-0.log").write_text("old")
   def result(r,run,name,dest,filename,parallel=False):
    if name=="result-2":raise RuntimeError("Could not download")
    if name.startswith("silent"):raise RuntimeError("none")
    Path(dest).mkdir(parents=True);Path(dest,"meta.json").write_text('{"shard":1,"exit":0}')
   with mock.patch.object(cloud,"download_unpack",side_effect=result):lost=cloud.collect_results({},1,out,[1,2],failed=True)
   self.assertEqual(lost,{2:"Could not download"})
   self.assertEqual([x["exit"] for x in cloud.summarize(out,[1,2])["shards"]],[0,None])
   self.assertEqual(list(Path(out,"logs").glob("*.log")),[])
 def test_cache_sync_uses_exact_requested_shards(self):
  with tempfile.TemporaryDirectory() as temp:
   wanted="Org_repo--jest--hash--Linux-X64--s1of1.tgz.age"
   assets={wanted:{"size":3,"updated_at":"now"},"Org_repo--jest--hash--Linux-X64--s1of12.tgz.age":{"size":999,"updated_at":"now"}}
   def gh(args,*a,**kw):
    if args[:2]==["release","download"]:Path(args[args.index("-D")+1],wanted).write_bytes(b"abc")
    return SimpleNamespace(returncode=0,stdout="",stderr="")
   with mock.patch.object(cloud,"mirror_dir",return_value=temp),mock.patch.object(cloud,"release_assets",return_value=assets),mock.patch.object(cloud,"gh",side_effect=gh) as call:
    cloud.cache_pull({"gh_user":"test","harness":"test/repo"},names={wanted},quiet=True)
   self.assertEqual(call.call_count,1)
 def test_failed_download_is_not_decrypted_and_disk_error_is_clear(self):
  with tempfile.TemporaryDirectory() as temp:
   with mock.patch.object(cloud,"gh",return_value=SimpleNamespace(returncode=1,stderr="no space left on device",stdout="")),mock.patch.object(cloud,"unpack") as unpack:
    with self.assertRaisesRegex(RuntimeError,"disk space"):cloud.download_unpack({"harness":"test/repo","gh_user":"test","key":"key"},1,"result-1",temp,"result.tgz.age")
   unpack.assert_not_called()
 def test_transient_download_retries_only_requested_artifact(self):
  with tempfile.TemporaryDirectory() as temp:
   attempts=[]
   def gh(args,*a,**kw):
    attempts.append(args)
    if len(attempts)==1:return SimpleNamespace(returncode=1,stderr="connection reset",stdout="")
    Path(args[args.index("-D")+1],"result.tgz.age").write_bytes(b"synthetic")
    return SimpleNamespace(returncode=0,stderr="",stdout="")
   with mock.patch.object(cloud,"gh",side_effect=gh),mock.patch.object(cloud,"unpack"),mock.patch.object(cloud.time,"sleep"):
    cloud.download_unpack({"harness":"test/repo","gh_user":"test","key":"key"},1,"result-1",temp,"result.tgz.age")
   self.assertEqual(len(attempts),2)
   self.assertTrue(all(a[a.index("-n")+1]=="result-1" for a in attempts))
class PackagingTests(unittest.TestCase):
 def helper(self):
  path=ROOT.parent/"lib"/"result_archive.py"
  self.assertTrue(path.exists(),"selective result packer is missing")
  spec=importlib.util.spec_from_file_location("result_archive_tests",path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
 def test_only_requested_payload_and_reports_are_packed(self):
  h=self.helper()
  with tempfile.TemporaryDirectory() as temp:
   p=Path(temp);out=p/"out";out.mkdir()
   for name in ["meta.json","jest.json","needed.tgz","unused-large.tgz"]:out.joinpath(name).write_text('{"exit":0}')
   h.pack(out,p/"result.tgz",["needed.tgz"])
   with tarfile.open(p/"result.tgz") as t:self.assertEqual(set(t.getnames()),{"meta.json","jest.json","needed.tgz"})
 def test_reports_only_omits_all_payloads(self):
  h=self.helper()
  with tempfile.TemporaryDirectory() as temp:
   p=Path(temp);out=p/"out";out.mkdir();(out/"meta.json").write_text('{"exit":0}');(out/"huge.tgz").write_bytes(b"x"*100)
   h.pack(out,p/"result.tgz",[])
   with tarfile.open(p/"result.tgz") as t:self.assertEqual(t.getnames(),["meta.json"])
 def test_paths_cannot_escape_the_output_directory(self):
  h=self.helper()
  with tempfile.TemporaryDirectory() as temp:
   p=Path(temp);out=p/"out";out.mkdir();(out/"meta.json").write_text('{"exit":0}')
   with self.assertRaises(ValueError):h.pack(out,p/"result.tgz",["../secret"])
class StreamingTests(unittest.TestCase):
 def archive(self):
  import gzip
  out=io.BytesIO()
  with tarfile.open(fileobj=out,mode="w:gz") as t:
   data=b'{"exit":0}';entry=tarfile.TarInfo("meta.json");entry.size=len(data);t.addfile(entry,io.BytesIO(data))
  return out.getvalue()
 def process(self,code):
  p=mock.Mock();p.stdout=io.BytesIO(self.archive());p.stderr=io.BytesIO(b"");p.wait.return_value=code;p.poll.return_value=code;return p
 def test_success_replaces_stale_output_in_reused_directory(self):
  with tempfile.TemporaryDirectory() as temp:
   dest=Path(temp)/"result";dest.mkdir();(dest/"stale.bin").write_bytes(b"old")
   with mock.patch.object(cloud.subprocess,"Popen",return_value=self.process(0)):
    cloud.unpack("encrypted","key",str(dest))
   self.assertEqual({p.name for p in dest.iterdir()},{"meta.json"})
 def test_failed_authentication_keeps_previous_results_untouched(self):
  with tempfile.TemporaryDirectory() as temp:
   dest=Path(temp)/"result";dest.mkdir();(dest/"stale.bin").write_bytes(b"old")
   with mock.patch.object(cloud.subprocess,"Popen",return_value=self.process(1)):
    with self.assertRaises(RuntimeError):cloud.unpack("encrypted","key",str(dest))
   self.assertEqual({p.name for p in dest.iterdir()},{"stale.bin"})

if __name__=="__main__":unittest.main()
